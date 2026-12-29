"""15-minute price watcher: Telegram alerts when price reaches the levels of this morning's scan.

Runs on the server kaitsu-vm every 15 minutes (systemd user timer trading-watcher, :07/:22/:37/:52). Reads the
scanners' JSON (the same files as the morning summary), pulls Yahoo 5-minute bars since the last check (so a touch
between two checks is not missed) and sends one message per run with the new events. Each event is sent once
(watch_state.json in .trading_alerts).
It only reads and notifies; the diaries are still decided by the morning scan on daily / 1h data.

Events
  Opening hour  armed zones with the trend: near (within 1 x the zone's risk of the limit), limit reached.
  S/D           listed setups (not skipped): near (within NEAR_ATR daily ATR), limit reached.
                open diary trades (both accounts): stop or target reached.
  V-turn        "V low in": price above the close needed (heads-up: the rule needs the DAILY close there).
                open diary trades: stop or target reached.
  Base pullback "base armed": price above the base top (heads-up: needs the daily close).
                "limit live": price at the 1h EMA20 limit of the last scan (the limit moves every hour).
                open trades: stop or target reached.
  Gold FVG      the gold tracker's own scan runs here every time (strategy-lab/strategies/trend4h/live_gold.py,
                Yahoo GC=F 1- / 5-minute bars, finished 15m candles): price in a live 4h gap, a new paper entry
                (15m sweep and close back), stop moved to breakeven, trade closed. Entries and exits are the rules'
                own, not a price test. Only entries / exits of the last 2 days are sent (the diary is rebuilt every run).
Prices: Yahoo, the same tickers as the scanners for indices / gold / oil (^NDX, GC=F, CL=F ...), XXXYYY=X for FX; silver = IB spot
(silver_ib.recent, SI=F scaled to spot as a backup), as in the scan;
NQ=F / ES=F for the opening hour (front month; the scan rolls a week before expiry, so near a roll the levels can
differ). Quiet outside the FX week (Fri 21:00 - Sun 21:00 UTC).

Usage: python scheduled/price_watcher.py            # check and send
       python scheduled/price_watcher.py --dry-run  # print only, state unchanged
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
os.environ.setdefault("IB_DATA_PORT", "4005")             # paper 2, as in trading-morning.service.d (4002 is off since 2026-12-12)
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "Seasonality")]
import silver_ib                                          # noqa: E402
import telegram_alerts as A                               # noqa: E402

STATE = A.CFG / "watch_state.json"
LOG = Path(__file__).resolve().parent / "logs" / "watcher.log"
NEAR_ATR = 0.3             # S/D: daily ATR from the limit
OH_NEAR_R = 1.0            # opening hour: zone risks from the limit
TICKER = {"NDX": "^NDX", "US500": "^GSPC", "US30": "^DJI", "US2000": "^RUT", "XAUUSD": "GC=F", "XAGUSD": "SI=F",
          "USOIL": "CL=F", "DXY": "DX-Y.NYB", "NQ": "NQ=F", "ES": "ES=F", "HEATOIL": "HO=F", "GASOLINE": "RB=F",
          "USDJPY": "JPY=X", "USDCAD": "CAD=X", "USDCHF": "CHF=X"}


def ticker(m):
    return TICKER.get(m, f"{m}=X" if len(m) == 6 else None)


def yahoo_5m(t, days="2d"):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(t)}?interval=5m&range={days}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    r = json.load(urllib.request.urlopen(req, timeout=20))["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    return [(ts, h, l, c) for ts, h, l, c in zip(r["timestamp"], q["high"], q["low"], q["close"])
            if h is not None and l is not None and c is not None]


def silver_since(since):
    try:
        rows, why = silver_ib.recent(lambda: yahoo_5m("SI=F", "5d"))
        if why:
            log(f"XAGUSD: {why}")
        rows = [x for x in rows if x[0] + 300 > since]
        return (max(x[1] for x in rows), min(x[2] for x in rows), rows[-1][3]) if rows else None
    except Exception as e:
        log(f"XAGUSD: {e}")
        return None


def bars_since(m, since):
    """(high, low, last) of Yahoo 5-minute bars after `since` (unix seconds), or None."""
    if m == "XAGUSD":
        return silver_since(since)
    t = ticker(m)
    if not t:
        return None
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(t)}?interval=5m&range=2d"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        r = json.load(urllib.request.urlopen(req, timeout=20))["chart"]["result"][0]
        q = r["indicators"]["quote"][0]
        rows = [(ts, h, l, c) for ts, h, l, c in zip(r["timestamp"], q["high"], q["low"], q["close"])
                if h is not None and l is not None and c is not None and ts + 300 > since]
        if not rows:
            return None
        return max(x[1] for x in rows), min(x[2] for x in rows), rows[-1][3]
    except Exception as e:
        log(f"{m} ({t}): {e}")
        return None


_RAW = {}


def bars_between(m, t0, t1):
    """(high, low) of Yahoo 5-minute bars starting in [t0, t1) (unix seconds), or None (cached per run)."""
    t = ticker(m)
    if not t:
        return None
    if t not in _RAW:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(t)}?interval=5m&range=2d"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            r = json.load(urllib.request.urlopen(req, timeout=20))["chart"]["result"][0]
            q = r["indicators"]["quote"][0]
            _RAW[t] = [(ts, h, l) for ts, h, l in zip(r["timestamp"], q["high"], q["low"]) if h is not None and l is not None]
        except Exception as e:
            log(f"{m} ({t}): {e}")
            _RAW[t] = []
    rows = [x for x in _RAW[t] if t0 <= x[0] < t1]
    return (max(x[1] for x in rows), min(x[2] for x in rows)) if rows else None


def oh_used_on_base_evening(z):
    """The opening hour rule counts a touch by the New York calendar day: one from the 18:00 reopen to midnight of the
    base day is a same-day touch that uses the zone up without a trade (ohz_evening.py: such fills lose -0.49R). The
    morning scan only has data to the 17:00 close, so it still lists such a zone as armed - check that evening here."""
    base = datetime.strptime(z["base_day"], "%Y-%m-%d").replace(tzinfo=NY)
    t0, t1 = (base + timedelta(hours=18)).timestamp(), (base + timedelta(days=1)).timestamp()
    if t1 > time.time() or time.time() - t0 > 40 * 3600:              # evening not over / outside Yahoo's 2 days
        return False
    b = bars_between(z["sym"], t0, t1)
    return bool(b) and reached(z["dir"], z["entry"], b[0], b[1])


def log(msg):
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M} {msg}\n")


def market_open(now):
    wd, h = now.weekday(), now.hour                       # UTC
    return not (wd == 5 or (wd == 4 and h >= 21) or (wd == 6 and h < 21))


def reached(d, level, hi, lo):
    """Did the bars trade at a buy (d=1, from above) / sell (d=-1, from below) limit?"""
    return lo <= level if d == 1 else hi >= level


def exits(t_dir, stop, target, hi, lo):
    if t_dir == 1:
        return "stop" if lo <= stop else "target" if hi >= target else None
    return "stop" if hi >= stop else "target" if lo <= target else None


def stop_note(d, stop, hi, lo):
    """Extra text when the bars also traded through the stop after a limit was reached."""
    return " ⚠️ The stop was reached too: the paper trade probably filled and lost 1R." if         (lo <= stop if d == 1 else hi >= stop) else ""


def gold_events():
    """[(key, message)] from a fresh gold tracker scan (it rewrites trend4h/live/latest.json)."""
    try:
        sys.path.insert(0, str(A.LAB / "trend4h"))
        import live_gold
        live_gold.main()
    except Exception as ex:                               # the other alerts must still go out
        log(f"gold scan failed: {ex}")
        return []
    g = A.load(A.LAB / "trend4h" / "live" / "latest.json") or {}
    recent = (datetime.fromisoformat(g["data_to"]) - timedelta(days=2)).strftime("%Y-%m-%d %H:%M") if g.get("data_to") else ""
    px, side = A.px, A.side
    out = []
    bt = g.get("big_gap_backtest") or {}
    for z in g.get("gaps", []):
        if z.get("big_gap"):                              # the biggest gaps earned most of the R: say it loudly, once
            wk = {True: "with the weekly trend", False: "AGAINST the weekly trend"}.get(z.get("weekly_with"), "weekly trend unknown")
            out.append((f"GOLD|biggap|{z['gap_time']}|{z['dir']}",
                        f"🚨🚨 BIG GOLD GAP - {side(z['dir']).upper()} 🚨🚨\n"
                        f"Gap {px(z['gap_low'])}–{px(z['gap_high'])}, {z.get('gap_size')} x the 4h ATR (big = {g.get('big_gap')} or more), "
                        f"{wk}. Valid until {str(z.get('expires', ''))[:16]} New York.\n"
                        f"These are the gaps that made most of the R in the backtest: {bt.get('avgR3', 0):+.2f}R per trade at 3R "
                        f"(all other gaps {bt.get('other_avgR3', 0):+.2f}R), and {bt.get('hit5')}% ran to 5R, {bt.get('hit8')}% to 8R "
                        f"before the stop ({bt.get('signals')} signals).\n"
                        f"SWING CANDIDATE: take the 15m entry in the gap and consider holding part past 3R "
                        f"(5R target {bt.get('avgR5', 0):+.2f}R, 8R {bt.get('avgR8', 0):+.2f}R per trade). "
                        f"Now: {z['step']} ({abs(z['dist_pts']):.0f} pts away)."))
        if z.get("touched"):
            out.append((f"GOLD|gap|{z['gap_time']}|{z['dir']}|in",
                        f"👀 Gold in the {side(z['dir']).lower()} gap {px(z['gap_low'])}–{px(z['gap_high'])}: {z['step']}."))
    for t in g.get("trades", []):
        d = side(t["dir"])
        if t["entry_time"] >= recent:
            out.append((f"GOLD|{t['entry_time']}|entry",
                        f"🟢 Gold {d} entered {px(t['entry'])} ({t['entry_time'][5:16]} New York, 15m sweep and close back"
                        f" in the gap {px(t['gap_low'])}–{px(t['gap_high'])}). Stop {px(t['stop'])}, breakeven from "
                        f"{px(t['be_at'])}, target {px(t['target'])} (3R)."
                        + (f"\n🚨 BIG GAP ENTRY ({t.get('gap_size')} x the 4h ATR) - swing candidate: 5R is "
                           f"{px(t['entry'] + t['dir'] * 5 * t['risk_pts'])}, 8R is {px(t['entry'] + t['dir'] * 8 * t['risk_pts'])}. "
                           f"The paper diary still exits at 3R." if t.get("big_gap") else "")))
        if t["status"] == "open" and t.get("be_active"):
            out.append((f"GOLD|{t['entry_time']}|be", f"🔒 Gold {d} from {px(t['entry'])}: +1R reached, stop to breakeven."))
        if t["status"] != "open" and t.get("exit_time", "") >= recent:
            icon = {"target": "✅", "stop": "❌"}.get(t["status"], "⚪")
            out.append((f"GOLD|{t['entry_time']}|exit",
                        f"{icon} Gold {d} from {px(t['entry'])} closed: {t['status']} at {px(t['exit_price'])}, "
                        f"{t['R']:+.2f}R. Paper balance {g['account']['balance']:,.2f}."))
    return out


def checks():
    """[(key, market, test(hi, lo, last) -> message or None)] from the morning JSON."""
    out = []
    px, side = A.px, A.side
    lab = A.LAB
    o = A.load(lab / "globex-trap" / "live" / "latest.json") or {}
    today = datetime.now(NY).strftime("%Y-%m-%d")                     # the rule's day is the New York calendar day
    for z in o.get("armed", []):
        if z.get("status") != "armed" or not z.get("trend_ok") or z.get("valid_from", today) > today:
            continue
        if oh_used_on_base_evening(z):
            log(f"OH {z['sym']} {z['entry']}: touched on the base-day evening - used up, no alerts")
            continue
        d, ent, risk = z["dir"], z["entry"], abs(z["entry"] - z["stop"])
        k = f"OH|{z['sym']}|{z['base_start']}|{d}"
        out.append((k + "|hit", z["sym"], lambda hi, lo, c, z=z, d=d, ent=ent: (
            f"🎯 OH {z['sym']} {side(d)} limit {px(ent)} reached (last {px(c)}). Stop {px(z['stop'])}, "
            f"target {px(z['target'])}." + stop_note(d, z["stop"], hi, lo) if reached(d, ent, hi, lo) else None)))
        out.append((k + "|near", z["sym"], lambda hi, lo, c, z=z, d=d, ent=ent, risk=risk: (
            f"👀 OH {z['sym']} {side(d)} near the limit {px(ent)}: last {px(c)} ({abs(c - ent) / risk:.1f} R away)."
            if abs(c - ent) <= OH_NEAR_R * risk and not reached(d, ent, hi, lo) else None)))
    for t in (o.get("diary") or {}).get("trades", []):
        if t.get("status") == "open":
            out.append((f"OH|{t['sym']}|{t['base_start']}|exit", t["sym"], lambda hi, lo, c, t=t: (
                lambda r: f"{'❌' if r == 'stop' else '✅'} OH {t['sym']} {side(t['dir'])} {r} reached "
                          f"({px(t['stop'] if r == 'stop' else t['target'])})." if r else None)(
                exits(t["dir"], t["stop"], t["target"], hi, lo))))

    s = A.load(lab / "weekly_sd_zones" / "live" / "latest.json") or {}
    for x in s.get("setups", []):
        if x.get("skip"):
            continue
        ch = (s.get("charts") or {}).get(x["market"])
        if not ch or not x.get("dist_atr"):
            continue
        atr = abs(ch["candles"][-1][4] - x["entry"]) / x["dist_atr"]
        d, ent = x["dir"], x["entry"]
        k = f"SD|{x['market']}|{d}|{x['zone_formed']}"
        tail = f" Stop {px(x['stop'])}, target {px(x['target'])} ({x['target_R']:.1f}R), size {x.get('size', 1):g}, {x.get('source', '')}."
        out.append((k + "|hit", x["market"], lambda hi, lo, c, x=x, d=d, ent=ent, tail=tail: (
            f"🎯 S/D {x['market']} {side(d)} limit {px(ent)} reached (last {px(c)}).{tail}" + stop_note(d, x["stop"], hi, lo)
            if reached(d, ent, hi, lo) else None)))
        out.append((k + "|near", x["market"], lambda hi, lo, c, x=x, d=d, ent=ent, atr=atr, tail=tail: (
            f"👀 S/D {x['market']} {side(d)} near the limit {px(ent)}: last {px(c)} ({abs(c - ent) / atr:.2f} ATR).{tail}"
            if atr > 0 and abs(c - ent) <= NEAR_ATR * atr and not reached(d, ent, hi, lo) else None)))
    for t in (s.get("diary") or {}).get("trades", []):
        if t.get("status") != "open":
            continue
        d = 1 if t["dir"] == "BUY" else -1
        acct = "dealers" if t.get("source") == "dealers" else "season"
        out.append((f"SD|{t['id']}|exit", t["market"], lambda hi, lo, c, t=t, d=d, acct=acct: (
            lambda r: f"{'❌' if r == 'stop' else '✅'} S/D {t['market']} {t['dir']} [{acct}] {r} reached "
                      f"({px(float(t['stop'] if r == 'stop' else t['target']))})." if r else None)(
            exits(d, float(t["stop"]), float(t["target"]), hi, lo))))

    v = A.load(lab / "base_breakout" / "live" / "latest.json") or {}
    for t in v.get("tracker", []):
        if t.get("stage") == 3 and t.get("close_needed"):
            out.append((f"VT|{t['market']}|{t['low_day']}|above", t["market"], lambda hi, lo, c, t=t: (
                f"📈 V-turn {t['market']} trades above the close needed {px(t['close_needed'])} (last {px(c)}). "
                f"A daily close there by {t['deadline']} means: enter at the next open." if hi >= t["close_needed"] else None)))
    for t in v.get("diary", []):
        if t.get("status") == "open":
            out.append((f"VT|{t['market']}|{t['entry_day']}|exit", t["market"], lambda hi, lo, c, t=t: (
                lambda r: f"{'❌' if r == 'stop' else '✅'} V-turn {t['market']} long {r} reached." if r else None)(
                exits(1, t["stop"], t["target"], hi, lo))))

    p = A.load(lab / "base_breakout" / "live" / "pullback.json") or {}
    for t in p.get("tracker", []):
        if t.get("stage") == 2:
            out.append((f"PB|{t['market']}|{t['base_top']}|break", t["market"], lambda hi, lo, c, t=t: (
                f"📈 Pullback {t['market']} trades above the base top {px(t['base_top'])} (last {px(c)}). "
                f"A daily close above it starts the 10-day limit at the 1h EMA20." if hi >= t["base_top"] else None)))
        elif t.get("stage") == 3 and t.get("armed") and t.get("limit"):
            out.append((f"PB|{t['market']}|{t['base_top']}|{datetime.now():%Y-%m-%d}|hit", t["market"],
                        lambda hi, lo, c, t=t: (
                f"🎯 Pullback {t['market']} at the 1h EMA20 limit {px(t['limit'])} of the last scan (last {px(c)}). "
                f"Stop {px(t['stop'])}. The limit moves every hour - check the 1h chart." if lo <= t["limit"] else None)))
    for t in p.get("diary", []):
        if t.get("status") == "open":
            out.append((f"PB|{t['market']}|{t['entry_day']}|exit", t["market"], lambda hi, lo, c, t=t: (
                lambda r: f"{'❌' if r == 'stop' else '✅'} Pullback {t['market']} long {r} reached." if r else None)(
                exits(1, t["stop"], t["target"], hi, lo))))
    return out


def main():
    if sys.stdout:                                        # None under pythonw (Task Scheduler)
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    dry = "--dry-run" in sys.argv
    now = datetime.now(timezone.utc)
    if not market_open(now) and "--force" not in sys.argv:
        return
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    since = st.get("_last", time.time() - 20 * 60)
    since = max(since, time.time() - 6 * 3600)            # after a sleep: look back at most 6 hours
    sent = st.get("sent", {})
    cs = checks()
    cache, msgs = {}, []
    for key, m, test in cs:
        if key in sent:
            continue
        if key.startswith("OH|") and key.endswith("|near") and key[:-4] + "hit" in sent:
            continue                                      # first touch only: the zone is used up once its limit was hit
        if m not in cache:
            cache[m] = bars_since(m, since)
        b = cache[m]
        if not b:
            continue
        msg = test(*b)
        if msg:
            msgs.append(msg)
            sent[key] = now.strftime("%Y-%m-%d %H:%M")
    for key, msg in gold_events():
        if key not in sent:
            msgs.append(msg)
            sent[key] = now.strftime("%Y-%m-%d %H:%M")
    if msgs:
        text = "\n\n".join(A.e(x) for x in msgs) + (f'\n\n<a href="{A.SD_URL}">S/D</a> · <a href="{A.OH_URL}">Opening hour</a>'
                                                    f' · <a href="{A.VT_URL}">V-turn</a> · <a href="{A.GOLD_URL}">Gold</a>')
        print(text)
    log(f"{len(cs)} checks, {len(cache)} markets, {len(msgs)} new events")
    if dry:
        return
    if msgs and not A.send(text):
        log("!!! telegram send failed")
        return
    cutoff = time.time() - 14 * 86400                     # forget events older than two weeks
    sent = {k: v for k, v in sent.items()
            if datetime.strptime(v, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp() > cutoff}
    STATE.write_text(json.dumps({"_last": time.time(), "sent": sent}, indent=0), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as ex:                               # pythonw has no console: keep the error in the log
        import traceback
        log("!!! " + traceback.format_exc().replace("\n", " | "))
        raise
