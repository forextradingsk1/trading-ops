"""Chart pictures for the Telegram morning summary (used by telegram_alerts.py).

One PNG per setup worth a look, drawn from the candles the scanners already store in their JSON:
  Opening hour  armed zones with the trend          15-minute candles, zone, limit / stop / target
  S/D           setups within SD_NEAR_ATR            daily candles, zone, weekly zones, limit / stop / target
  V-turn        enter next open, V low in            daily candles, V low, close needed, stop
  Base pullback limit live, base armed               1-hour candles, EMA20 / 50 / 100, base top, stop
At most MAX_CHARTS, in that order of priority, sent as albums of up to 10.
"""
from __future__ import annotations

import json
import uuid
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                           # noqa: E402
from matplotlib.patches import Rectangle                  # noqa: E402

MAX_CHARTS = 30          # sent as albums of up to 10 (Telegram's limit)
BG, FG, GRID = "#131722", "#d1d4dc", "#2a2e39"
UP, DN = "#26a69a", "#ef5350"
C_LIM, C_STOP, C_TGT, C_ZONE, C_WK = "#2962ff", "#ef5350", "#26a69a", "#ffb74d", "#9e9e9e"


def _px(x):
    x = float(x)
    return f"{x:,.2f}" if x >= 1000 else f"{x:.5g}" if x < 10 else f"{x:.3f}"


def _labels(times):
    out = []
    for t in times:
        if isinstance(t, (int, float)):                   # unix seconds (wall clock sent as UTC)
            out.append(datetime.fromtimestamp(t, timezone.utc).strftime("%d %b %H:%M"))
        else:
            out.append(datetime.strptime(str(t)[:10], "%Y-%m-%d").strftime("%d %b"))
    return out


def draw(path, title, bars, lines=(), boxes=(), series=(), note=""):
    """bars: [t, o, h, l, c]; lines: (price, color, label, style); boxes: (lo, hi, color, alpha, x0 index or None);
    series: (values aligned with bars, color, label)."""
    fig, ax = plt.subplots(figsize=(9, 5), dpi=110)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    n = len(bars)
    w = 0.6
    for i, (_, o, h, l, c) in enumerate(bars):
        col = UP if c >= o else DN
        ax.vlines(i, l, h, color=col, linewidth=0.8)
        ax.add_patch(Rectangle((i - w / 2, min(o, c)), w, max(abs(c - o), (h - l) * 0.002 or 1e-9), color=col))
    right = n + max(3, n // 12)
    for lo, hi, col, a, x0 in boxes:
        x = (x0 if x0 is not None else 0) - 0.5
        ax.add_patch(Rectangle((x, lo), right - x, hi - lo, color=col, alpha=a, linewidth=0))
    for vals, col, lab in series:
        ax.plot(range(n), vals, color=col, linewidth=1, label=lab)
    for p, col, lab, ls in lines:
        ax.axhline(p, color=col, linewidth=1.1, linestyle=ls)
        ax.text(right, p, f" {lab} {_px(p)}", color=col, va="center", fontsize=8, clip_on=False)
    ax.set_xlim(-1, right)
    lo = min(b[3] for b in bars)
    hi = max(b[2] for b in bars)
    for p, *_ in lines:
        lo, hi = min(lo, p), max(hi, p)
    pad = (hi - lo) * 0.05
    ax.set_ylim(lo - pad, hi + pad)
    labs = _labels([b[0] for b in bars])
    step = max(1, n // 7)
    ax.set_xticks(range(0, n, step))
    ax.set_xticklabels(labs[::step], fontsize=8)
    ax.tick_params(colors=FG, labelsize=8)
    ax.yaxis.tick_left()
    ax.grid(color=GRID, linewidth=0.6)
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.set_title(title, color=FG, fontsize=11, loc="left")
    if note:
        ax.text(0.01, 0.02, note, transform=ax.transAxes, color=FG, fontsize=8, alpha=0.8)
    if series:
        ax.legend(loc="upper left", fontsize=7, facecolor=BG, edgecolor=GRID, labelcolor=FG)
    fig.subplots_adjust(left=0.08, right=0.86, top=0.92, bottom=0.08)
    fig.savefig(path, facecolor=BG)
    plt.close(fig)
    return path


def _side(d):
    return "BUY" if d in (1, "BUY") else "SELL"


def build(lab: Path, out: Path, sd_near_atr: float):
    """Render the charts; returns [(png path, caption)] in priority order, at most MAX_CHARTS."""
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.png"):
        f.unlink()
    res = []

    def load(p):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None

    o = load(lab / "globex-trap" / "live" / "latest.json")
    if o:
        for z in o.get("armed", []):
            if z.get("status") != "armed" or not z.get("trend_ok"):
                continue
            bars = o["charts"][z["sym"]]["candles"][-160:]
            cap = f"OH {z['sym']} {_side(z['dir'])} limit {_px(z['entry'])} · {z['dist_atr']:.1f} ATR · until {z['expires']}"
            res.append((draw(out / f"oh_{z['sym']}_{z['entry']}.png", cap, bars,
                             [(z["entry"], C_LIM, "limit", "-"), (z["stop"], C_STOP, "stop", "--"),
                              (z["target"], C_TGT, "target", "--")],
                             [(z["zone_low"], z["zone_high"], C_ZONE, 0.25, None)], note="15-minute, New York time"), cap))

    s = load(lab / "weekly_sd_zones" / "live" / "latest.json")
    if s:
        near = sorted([x for x in s.get("setups", []) if not x.get("skip") and x.get("dist_atr", 99) <= sd_near_atr],
                      key=lambda x: x["dist_atr"])
        for x in near:
            ch = s["charts"].get(x["market"])
            if not ch:
                continue
            bars = ch["candles"][-90:]
            boxes = [(x["zone_low"], x["zone_high"], C_ZONE, 0.3, None)]
            boxes += [(wz["low"], wz["high"], C_WK, 0.15, None) for wz in ch.get("weekly", [])]
            src = x.get("source", "")
            intr = ""
            if x.get("open_trades"):
                t = x["open_trades"][0]
                intr = f" · in trade {t['dir']} {t['R']:+.2f}R"
            cap = (f"S/D {x['market']} {_side(x['dir'])} limit {_px(x['entry'])} · {x['target_R']:.1f}R · "
                   f"{x['dist_atr']:.2f} ATR · {src}{intr}")
            res.append((draw(out / f"sd_{x['market']}_{x['dir']}.png", cap, bars,
                             [(x["entry"], C_LIM, "limit", "-"), (x["stop"], C_STOP, "stop", "--"),
                              (x["target"], C_TGT, "target", "--")], boxes,
                             note="daily · orange = zone, grey = weekly zones"), cap))

    v = load(lab / "base_breakout" / "live" / "latest.json")
    if v:
        tk = sorted([t for t in v.get("tracker", []) if t.get("stage") in (3, 4)],
                    key=lambda t: (-t["stage"], t.get("to_go_atr", 9)))
        for t in tk:
            bars = v["charts"].get(t["market"], [])[-90:]
            if not bars:
                continue
            ln = [(t["low"], C_ZONE, "V low", "-"), (t["stop"], C_STOP, "stop", "--")]
            if t["stage"] == 3:
                ln.append((t["close_needed"], C_LIM, "close needed", "-"))
                cap = (f"V-turn {t['market']} V low in · close ≥ {_px(t['close_needed'])} by {t['deadline']} "
                       f"({t['to_go_atr']:.2f} ATR to go)")
            else:
                cap = f"V-turn {t['market']} ENTER next open"
            res.append((draw(out / f"vt_{t['market']}.png", cap, bars, ln, note="daily"), cap))

    p = load(lab / "base_breakout" / "live" / "pullback.json")
    if p:
        for t in [t for t in p.get("tracker", []) if t.get("stage") in (2, 3)]:
            ch = p["charts"].get(t["market"])
            if not ch:
                continue
            k = 160
            bars = ch["bars"][-k:]
            ser = [(ch["ema20"][-k:], C_LIM, "EMA20"), (ch["ema50"][-k:], C_ZONE, "EMA50"),
                   (ch["ema100"][-k:], C_WK, "EMA100")]
            ln = [(t["base_top"], C_TGT, "base top", "-"),
                  (t["stop"], C_STOP, "stop" if t["stage"] == 3 else "stop after break", "--")]
            cap = (f"Pullback {t['market']} {t['stage_name']} · close > {_px(t['base_top'])} "
                   f"({t.get('to_break_atr', 0):.2f} ATR)")
            res.append((draw(out / f"pb_{t['market']}.png", cap, bars, ln, series=ser, note="1-hour"), cap))
    return res[:MAX_CHARTS]


def send_album(token, chat, charts):
    """sendMediaGroup (2-10 pictures) or sendPhoto (1), multipart upload; more than 10 go as several albums."""
    if not charts:
        return True
    if len(charts) > 10:
        return all([send_album(token, chat, charts[i:i + 10]) for i in range(0, len(charts), 10)])
    bnd = uuid.uuid4().hex
    parts, media = [], []
    for i, (path, cap) in enumerate(charts):
        media.append({"type": "photo", "media": f"attach://p{i}", "caption": cap[:1000]})
        parts.append((f"p{i}", Path(path).name, Path(path).read_bytes()))
    fields = {"chat_id": chat}
    if len(charts) == 1:
        method = "sendPhoto"
        fields["caption"] = charts[0][1]
        parts = [("photo", parts[0][1], parts[0][2])]
    else:
        method = "sendMediaGroup"
        fields["media"] = json.dumps(media)
    body = b""
    for k, val in fields.items():
        body += f"--{bnd}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{val}\r\n".encode()
    for name, fn, data in parts:
        body += (f"--{bnd}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{fn}\"\r\n"
                 f"Content-Type: image/png\r\n\r\n").encode() + data + b"\r\n"
    body += f"--{bnd}--\r\n".encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={bnd}"})
    return json.load(urllib.request.urlopen(req, timeout=120)).get("ok")
