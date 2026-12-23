"""IB Gateway watchdog (kaitsu-vm, systemd user service ib-watchdog.service; added 2026-11-04).

Why: on 2026-11-04 00:40 UTC both paper gateways lost IBKR, stopped on a login dialog IBC does not handle and stayed
offline for 14 h while the containers looked healthy (the bots' API sockets stay up, every request times out).

What it does, per paper gateway (the live gateway is never touched):
  - keeps its own API connection (clientId 97) and listens for 1100 (IBKR lost) / 1101-1102 (restored);
  - every PROBE_S seconds asks for 30 minutes of EURUSD 1-min midpoint bars (30 s timeout) - the request that timed
    out all day on 2026-11-04;
  - the gateway is DOWN when an 1100 has not been followed by 1101/1102, the probe has failed, or the API port
    refuses connections. DOWN for DOWN_MIN minutes in a row -> `docker restart <gateway>` and a Telegram message.
  - A "competing live session" / "TWS session is connected from a different IP address" refusal (10197 / 162) is not a gateway fault: a restart cannot fix it
    (the live user is logged in elsewhere), so it is reported once per episode, never restarted.
  - At most one restart per COOLDOWN_MIN per gateway and MAX_PER_DAY per gateway per UTC day; after that only a
    Telegram message.
Usage: python ib_watchdog.py          (the service loop)
       python ib_watchdog.py --check  (one probe of each gateway, clientId 96, prints the state, no restarts)
Log: stdout (journalctl --user -u ib-watchdog).
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import logging
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

from ib_insync import IB, Forex

GATEWAYS = {"ib-gateway-paper-2": 4005}                          # paper 1 off since 2026-12-12     # container -> host port (127.0.0.1)
CLIENT_ID = 97
CHECK_CLIENT_ID = 96                                   # --check runs beside the service
PROBE_S = 300
PROBE_TIMEOUT_S = 30
DOWN_MIN = 10
COOLDOWN_MIN = 30
MAX_PER_DAY = 4
COMPETING = ("competing live session", "connected from a different ip address")   # 10197 / 162
CFG = Path.home() / ".trading_alerts"

log = logging.getLogger("ib_watchdog")


def telegram(text):
    try:
        tok = (CFG / "telegram_token.txt").read_text(encoding="utf-8-sig").strip()
        chat = (CFG / "telegram_chat_id.txt").read_text(encoding="utf-8-sig").strip()
        data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data, timeout=15).read()
    except Exception as e:                                             # noqa: BLE001 - the watchdog must not die
        log.warning("telegram failed: %s", e)


class Watch:
    def __init__(self, name, port, client_id=CLIENT_ID):
        self.name, self.port, self.client_id = name, port, client_id
        self.ib = IB()
        self.lost_at = None            # time of an 1100 not yet followed by 1101 / 1102
        self.competing = False
        self.down_since = None
        self.restarts = []             # restart times (epoch)
        self.state = "unknown"
        self.ib.errorEvent += self.on_error

    def on_error(self, req_id, code, msg, contract):
        if code == 1100:
            self.lost_at = self.lost_at or time.time()
            log.warning("%s: 1100 IBKR connectivity lost", self.name)
        elif code in (1101, 1102):
            if self.lost_at:
                log.info("%s: %s restored after %.0f s", self.name, code, time.time() - self.lost_at)
            self.lost_at = None
        elif any(k in (msg or "").lower() for k in COMPETING):
            self.competing = True

    async def connect(self):
        if self.ib.isConnected():
            return True
        try:
            await self.ib.connectAsync("127.0.0.1", self.port, clientId=self.client_id, timeout=15, readonly=True)
            return True
        except Exception as e:                                         # noqa: BLE001
            log.warning("%s: API connect failed: %s", self.name, e)
            return False

    async def probe(self):
        """-> (state, detail); state in ok / down / competing."""
        if not await self.connect():
            return "down", "API port refuses connections"
        if self.lost_at:
            return "down", f"1100 IBKR lost {time.time() - self.lost_at:.0f} s ago, not restored"
        self.competing = False
        try:
            bars = await asyncio.wait_for(self.ib.reqHistoricalDataAsync(
                Forex("EURUSD"), "", "1800 S", "1 min", "MIDPOINT", useRTH=False), PROBE_TIMEOUT_S)
        except asyncio.TimeoutError:
            bars = None
        if bars:
            return "ok", f"{len(bars)} EURUSD bars, last {bars[-1].date}"
        if self.competing:
            return "competing", "data refused: competing live session (the live user is logged in elsewhere)"
        return "down", f"historical data probe failed (no bars in {PROBE_TIMEOUT_S} s)"

    def may_restart(self, now):
        today = dt.datetime.utcfromtimestamp(now).date()
        if self.restarts and now - self.restarts[-1] < COOLDOWN_MIN * 60:
            return False
        return sum(dt.datetime.utcfromtimestamp(t).date() == today for t in self.restarts) < MAX_PER_DAY

    def restart(self, detail):
        now = time.time()
        if not self.may_restart(now):
            log.error("%s: down, restart limit reached - not restarting (%s)", self.name, detail)
            if self.state != "limit":
                telegram(f"IB watchdog: {self.name} is still down ({detail}); restart limit reached, check it by hand.")
            self.state = "limit"
            return
        log.error("%s: down %d min (%s) -> docker restart", self.name, DOWN_MIN, detail)
        self.ib.disconnect()
        r = subprocess.run(["docker", "restart", self.name], capture_output=True, text=True, timeout=180)
        self.restarts.append(now)
        self.lost_at, self.down_since = None, None
        ok = r.returncode == 0
        log.info("%s: docker restart %s %s", self.name, "ok" if ok else "FAILED", (r.stderr or "").strip())
        telegram(f"IB watchdog: {self.name} was down {DOWN_MIN} min ({detail}); "
                 f"{'restarted' if ok else 'restart FAILED: ' + (r.stderr or '').strip()[:200]}.")

    async def step(self):
        state, detail = await self.probe()
        now = time.time()
        if state == "down":
            self.down_since = self.down_since or now
            log.warning("%s: DOWN %s (for %.0f min)", self.name, detail, (now - self.down_since) / 60)
            if now - self.down_since >= DOWN_MIN * 60:
                self.restart(detail)
                return
        else:
            if self.down_since:
                log.info("%s: back up after %.0f min", self.name, (now - self.down_since) / 60)
            self.down_since = None
            if state == "competing" and self.state != "competing":
                log.warning("%s: %s", self.name, detail)
                telegram(f"IB watchdog: {self.name}: {detail}. Not a gateway fault - no restart.")
            elif state == "ok" and self.state != "ok":
                log.info("%s: ok (%s)", self.name, detail)
                if self.state == "competing":
                    telegram(f"IB watchdog: {self.name} gets market data again ({detail}).")
        self.state = state


async def run(check):
    ws = [Watch(n, p, CHECK_CLIENT_ID if check else CLIENT_ID) for n, p in GATEWAYS.items()]
    if check:
        for w in ws:
            state, detail = await w.probe()
            print(f"{w.name:20s} {state:10s} {detail}")
            w.ib.disconnect()
        return
    log.info("started: %s, probe every %d s, restart after %d min down", ", ".join(GATEWAYS), PROBE_S, DOWN_MIN)
    while True:
        for w in ws:
            try:
                await w.step()
            except Exception as e:                                     # noqa: BLE001
                log.exception("%s: step failed: %s", w.name, e)
        # while one is down, look every minute so the 10-minute clock is accurate
        await asyncio.sleep(60 if any(w.down_since for w in ws) else PROBE_S)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("ib_insync").setLevel(logging.ERROR)
    asyncio.run(run(a.check))


if __name__ == "__main__":
    main()
