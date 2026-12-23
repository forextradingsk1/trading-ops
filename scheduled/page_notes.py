"""Run notes of the four pages (scheduled/out/<page>/index.html), written from the scanners' JSON.

Replaces the RUN_NOTE / WEEK_NOTE paragraph of each page with the same summary lines as the Telegram morning message
(telegram_alerts.py sections, without the opened / closed events) - no Claude session needed, so it runs on the
server. Gold has no Telegram section; its note comes from trend4h/live/note.json.

Usage: python scheduled/page_notes.py      (after the templates are copied to scheduled/out, before sync_pages)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import telegram_alerts as A                               # noqa: E402

OUT = Path(__file__).resolve().parent / "out"


def gold():
    n = A.load(A.LAB / "trend4h" / "live" / "note.json")
    if not n:
        return ["<b>Gold FVG</b>: no data"]
    word = "up" if n.get("trend") == 1 else "down"
    out = [f"<b>Gold FVG</b> (4h trend {word} since {str(n.get('trend_since', ''))[:16]}, protected level "
           f"{A.px(n['trend_level'])}, last {A.px(n['last'])})"]
    for g in n.get("gaps", []):
        out.append(f"• {A.side(g['dir'])} gap {A.px(g['gap_low'])}-{A.px(g['gap_high'])} until {str(g.get('expires', ''))[:16]}: "
                   f"{A.e(g.get('step', ''))}")
    if not n.get("gaps"):
        out.append("• no live gap with the trend")
    for t in n.get("open", []):
        out.append(f"• open {t['id']} {A.side(t['dir'])} {A.px(t['entry'])}, stop {A.px(t.get('stop_now', t['stop']))}, "
                   f"target {A.px(t['target'])}, {float(t['R']):+.2f}R")
    if n.get("last_closed"):
        out.append("• last closed: " + ", ".join(f"{t['id']} {A.side(t['dir'])} {t['status']} {float(t['R']):+.2f}R"
                                                for t in n["last_closed"]))
    a = n.get("account") or {}
    if a:
        out.append(f"Balance {A.money(a['balance'])} ({a['ret_pct']:+.2f}%), {a['closed']} closed, {a['wins']} wins, "
                   f"{a['sum_R']:+.2f}R")
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    stamp = f"<i>Data run {A.e((A.load(A.LAB / 'weekly_sd_zones' / 'live' / 'latest.json') or {}).get('generated', '')[:16])}</i>"
    pages = {"opening-hour": ("RUN_NOTE", lambda: A.opening_hour({}, {})),
             "setups": ("WEEK_NOTE", lambda: A.sd_setups({}, {})),
             "vturn": ("RUN_NOTE", lambda: A.vturn({}, {})),
             "gold": ("RUN_NOTE", gold)}
    for page, (mark, build) in pages.items():
        f = OUT / page / "index.html"
        try:
            text = "<br>".join(build() + [stamp])
            h = f.read_text(encoding="utf-8")
            if f">{mark}<" not in h:
                print(f"!!! {page}: no {mark} placeholder")
                continue
            f.write_text(h.replace(f">{mark}<", f">{text}<", 1), encoding="utf-8")
            print(f"{page}: note written")
        except Exception as ex:                           # one page failing must not stop the others
            print(f"!!! {page}: {ex}")


REVIEW = Path(__file__).resolve().parent / "review_notes.json"


def review_box(date, text):
    return ("<!--REVIEW--><div style='background:#fff8e6;border:1px solid #e8d9a8;border-radius:6px;padding:10px 14px;"
            "margin:12px 0;color:#2b2b28;font:14px/1.5 system-ui,sans-serif'><b>Review " + date + ":</b> " + text +
            "</div><!--/REVIEW-->")


def add_review(f, date, text):
    """Insert (or replace) the review box after the page header (or after <body>). Idempotent."""
    import re
    h = f.read_text(encoding="utf-8")
    h = re.sub(r"<!--REVIEW-->.*?<!--/REVIEW-->", "", h, flags=re.S)
    box = review_box(date, text)
    if "</header>" in h:
        h = h.replace("</header>", "</header>" + box, 1)
    elif "<body>" in h:
        h = h.replace("<body>", "<body>" + box, 1)
    else:
        return False
    f.write_text(h, encoding="utf-8")
    return True


def reviews(root):
    import json
    if not REVIEW.exists():
        return
    r = json.load(open(REVIEW, encoding="utf-8"))
    for page, text in r["notes"].items():
        f = Path(root) / page / "index.html"
        if f.exists():
            print(f"{page}: review {'written' if add_review(f, r['date'], text) else 'NOT placed'}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--reviews":
        reviews(sys.argv[2])
    else:
        main()
        reviews(OUT)
