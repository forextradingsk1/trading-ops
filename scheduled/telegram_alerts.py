"""Telegram morning summary of the three paper strategies, sent after the morning update.

Reads the scanners' JSON (Opening Hour zones, Seasonal S/D setups, V-turn + base pullback) and sends one message:
armed / near setups and the diary trades opened or closed since the last message. Nothing here changes a rule or a
diary; it only reads.

Token and chat id live outside the repo: ~/.trading_alerts/telegram_token.txt / telegram_chat_id.txt (home folder).
seen.json there remembers which diary trades were already reported (the first run marks everything as seen).

After the text, chart pictures of those setups go as one album (telegram_charts.py).

Usage: python scheduled/telegram_alerts.py            # build and send
       python scheduled/telegram_alerts.py --dry-run  # print only, nothing sent, seen.json unchanged
"""
from __future__ import annotations

import html
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "strategy-lab" / "strategies"
CFG = Path.home() / ".trading_alerts"                     # C:\Users\kaipi\.trading_alerts, ~/.trading_alerts on the server
SEEN = CFG / "seen.json"
PAGES = "https://kaitsu-vm.tail01a6ac.ts.net:8444"  # tailnet pages (morning_update.sh)
OH_URL = f"{PAGES}/opening-hour/"
SD_URL = f"{PAGES}/setups/"
VT_URL = f"{PAGES}/vturn/"
GOLD_URL = f"{PAGES}/gold/"
SD_NEAR_ATR = 1.5          # S/D setups listed when within this many daily ATR of the limit


def load(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception as e:                                # a missing file must not stop the other sections
        print(f"cannot read {p}: {e}")
        return None


def e(x):
    return html.escape(str(x))


def side(d):
    return "BUY" if d in (1, "BUY") else "SELL"


def px(x):
    x = float(x)
    return f"{x:,.2f}" if x >= 1000 else f"{x:.5g}" if x < 10 else f"{x:.3f}"


def money(x):
    return f"{float(x):,.0f}"


def fi_time(ny):
    """Diary time (New York, no zone) as Finnish time, e.g. Mon 28 Dec 01:01."""
    if not ny:
        return "?"
    t = datetime.fromisoformat(str(ny)).replace(tzinfo=ZoneInfo("America/New_York"))
    return f"{t.astimezone(ZoneInfo('Europe/Helsinki')):%a %d %b %H:%M}"


def trade_events(trades, key, is_open, label, seen, new_seen):
    """Lines for trades first seen (opened) and trades whose status changed from open (closed)."""
    out = []
    for t in trades:
        k = key(t)
        st = "open" if is_open(t) else "closed"
        new_seen[k] = st
        old = seen.get(k)
        if old == st or (old is None and seen.get("_init") is None):
            continue
        if st == "open":
            out.append("🟢 " + label(t, False))
        elif old in (None, "open"):
            out.append(("⚪ " if old is None else "") + label(t, True))
    return out


def opening_hour(seen, new_seen):
    j = load(LAB / "globex-trap" / "live" / "latest.json")
    if not j:
        return ["<b>Opening hour</b>: no data"]
    tr = {m: ("▲" if v.get("trend_now") == 1 else "▼") for m, v in j["markets"].items()}
    out = [f"<b>Opening hour</b> (trend NQ {tr.get('NQ', '?')} ES {tr.get('ES', '?')})"]
    armed = [z for z in j.get("armed", []) if z.get("status") == "armed"]
    ok = [z for z in armed if z.get("trend_ok")]
    for z in ok:
        out.append(f"• {z['sym']} {side(z['dir'])} limit {px(z['entry'])}, stop {px(z['stop'])}, target {px(z['target'])}, "
                   f"{z['dist_atr']:.1f} ATR away, until {z['expires']}")
    if not ok:
        out.append("• no zone with the trend")
    if len(armed) > len(ok):
        out.append(f"• {len(armed) - len(ok)} armed against the trend (not traded)")

    def lab(t, closed):
        base = f"{t['sym']} {side(t['dir'])} {px(t['entry'])}"
        if closed:
            return (f"{base} closed: {t['status']} {t.get('R_net', t.get('R', 0)):+.2f}R ({float(t.get('pnl_money') or 0):+,.0f})"
                    f" · filled {fi_time(t.get('fill_time'))}, closed {fi_time(t.get('exit_time'))} Finnish time")
        return f"{base} filled {t.get('fill_time', '')[:16]}, stop {px(t['stop'])}, target {px(t['target'])}"
    out += trade_events(j["diary"]["trades"], lambda t: f"OH|{t['sym']}|{t['base_start']}|{t['dir']}",
                        lambda t: t.get("status") == "open", lab, seen, new_seen)
    a = j.get("account") or {}
    if a:
        out.append(f"Balance {money(a['balance'])} ({a['return_pct']:+.2f}%)")
    return out


def sd_setups(seen, new_seen):
    j = load(LAB / "weekly_sd_zones" / "live" / "latest.json")
    if not j:
        return ["<b>S/D zones</b>: no data"]
    out = ["<b>S/D zones</b>"]
    near = sorted([s for s in j.get("setups", []) if not s.get("skip") and s.get("dist_atr", 99) <= SD_NEAR_ATR],
                  key=lambda s: s["dist_atr"])
    for s in near:
        src = {"season": "season", "season + dealers": "season+dealers", "dealers": "dealers"}.get(s.get("source"), "")
        intr = ""
        if s.get("open_trades"):
            o = s["open_trades"][0]
            intr = f" · in trade {o['dir']} {o['R']:+.2f}R"
        out.append(f"• {s['market']} {side(s['dir'])} limit {px(s['entry'])}, stop {px(s['stop'])}, "
                   f"{s['target_R']:.1f}R, {s['dist_atr']:.2f} ATR away, size {s.get('size', 1):g} ({src}){intr}")
    if not near:
        out.append(f"• nothing within {SD_NEAR_ATR} ATR")
    rest = len([s for s in j.get("setups", []) if not s.get("skip")]) - len(near)
    if rest > 0:
        out.append(f"• {rest} more further away")

    def lab(t, closed):
        acct = "dealers" if t.get("source") == "dealers" else "season"
        base = f"{t['market']} {t['dir']} {px(t['entry'])} [{acct}]"
        if closed:
            return f"{base} closed: {t['status']} {float(t['R']):+.2f}R ({float(t.get('pnl_money') or 0):+,.0f})"
        return f"{base} filled {t['fill_date']}, stop {px(t['stop'])}, target {px(t['target'])}, size {t['size']}"
    out += trade_events(j["diary"]["trades"], lambda t: f"SD|{t['id']}", lambda t: t.get("status") == "open",
                        lab, seen, new_seen)
    a, d = j.get("account") or {}, j.get("account_dealers") or {}
    if a:
        out.append(f"Season {money(a['balance'])} ({a['return_pct']:+.2f}%), {a['open_trades']} open"
                   + (f" · Dealers {money(d['balance'])} ({d['return_pct']:+.2f}%), {d['open_trades']} open" if d else ""))
    return out


def vturn(seen, new_seen):
    j = load(LAB / "base_breakout" / "live" / "latest.json")
    p = load(LAB / "base_breakout" / "live" / "pullback.json")
    out = ["<b>V-turn</b>"]
    if j:
        tk = j.get("tracker", [])
        enter = [t for t in tk if t.get("stage") == 4]
        vlow = [t for t in tk if t.get("stage") == 3]
        for t in enter:
            out.append(f"• ENTER next open: {t['market']} ({e(t.get('note', ''))})")
        if vlow:
            out.append("• V low in: " + ", ".join(f"{t['market']} close ≥ {px(t['close_needed'])} by {t['deadline'][5:]}"
                                                  for t in vlow))
        if not enter and not vlow:
            out.append("• nothing at a V low")

        def lab(t, closed):
            base = f"{t['market']} long {px(t['entry'])}"
            if closed:
                return f"{base} closed: {t['status']} {float(t['R']):+.2f}R ({float(t.get('pnl_money') or 0):+,.0f})"
            return f"{base} entered {t['entry_day']}, stop {px(t['stop'])}, target {px(t['target'])}"
        out += trade_events(j.get("diary", []), lambda t: f"VT|{t['market']}|{t['entry_day']}",
                            lambda t: t.get("status") == "open", lab, seen, new_seen)
        a = j.get("account") or {}
        if a:
            out.append(f"Balance {money(a['balance'])} ({a['ret_pct']:+.2f}%)")
    if p:
        live = [t for t in p.get("tracker", []) if t.get("stage") == 3]
        armed = [t for t in p.get("tracker", []) if t.get("stage") == 2]
        bits = [f"{t['market']} limit live" for t in live] + \
               [f"{t['market']} base armed (close > {px(t['base_top'])}, {t['to_break_atr']:.2f} ATR)" for t in armed]
        out.append("<b>Base pullback</b>: " + (", ".join(bits) if bits else "nothing armed"))

        def lab2(t, closed):
            base = f"{t['market']} long {px(t['entry'])}"
            if closed:
                return f"{base} closed: {t['status']} {float(t['R']):+.2f}R ({float(t.get('pnl_money') or 0):+,.0f})"
            return f"{base} filled {t['entry_day']}, stop {px(t['stop'])}, target {px(t['target'])}"
        out += trade_events(p.get("diary", []), lambda t: f"PB|{t['market']}|{t['entry_day']}",
                            lambda t: t.get("status") == "open", lab2, seen, new_seen)
    return out


def send(text):
    tok = (CFG / "telegram_token.txt").read_text(encoding="utf-8-sig").strip()
    chat = (CFG / "telegram_chat_id.txt").read_text(encoding="utf-8-sig").strip()
    data = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML",
                                   "disable_web_page_preview": "true"}).encode()
    r = json.load(urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data=data, timeout=30))
    return r.get("ok")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # the task log is cp1252 otherwise
    dry = "--dry-run" in sys.argv
    seen = json.loads(SEEN.read_text(encoding="utf-8")) if SEEN.exists() else {}
    new_seen = {"_init": "1"}
    stamp = (load(LAB / "weekly_sd_zones" / "live" / "latest.json") or {}).get("generated", "")[:10]
    parts = [f"☀️ <b>Morning update {e(stamp)}</b>", ""]
    for sec in (opening_hour, sd_setups, vturn):
        parts += sec(seen, new_seen) + [""]
    parts.append(f'<a href="{OH_URL}">Opening hour</a> · <a href="{SD_URL}">S/D</a> · <a href="{VT_URL}">V-turn</a>'
                 f' · <a href="{GOLD_URL}">Gold</a>')
    parts.append("<i>Paper logs of fixed rules.</i>")
    text = "\n".join(parts)
    if not seen:
        text += "\n<i>First message: past diary trades are not listed.</i>"
    print(text)
    if dry:
        return
    if send(text):
        SEEN.write_text(json.dumps(new_seen, indent=0), encoding="utf-8")
        print("sent")
        try:                                              # pictures after the text; a failure here keeps the text
            import telegram_charts as TC
            charts = TC.build(LAB, CFG / "charts", SD_NEAR_ATR)
            tok = (CFG / "telegram_token.txt").read_text(encoding="utf-8-sig").strip()
            chat = (CFG / "telegram_chat_id.txt").read_text(encoding="utf-8-sig").strip()
            print(f"charts: {len(charts)} sent" if TC.send_album(tok, chat, charts) else "!!! charts not sent")
        except Exception as ex:
            print(f"!!! charts failed: {ex}")
    else:
        print("!!! telegram send failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
