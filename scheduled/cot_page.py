"""COT Extremes Board for the tailnet pages (scheduled/out/cot/index.html), written by rule - no Claude session.

Starts from the cot-page-report skill's template.html and replaces this week's text: the headline and dek, the
COT x Seasonality paragraphs and bind-rows, the per-symbol takeaways and the footer's report week. Inputs, all next
to the page in scheduled/out/cot (cot_weekly.sh puts them there):
  chart_data.json    strategy-lab/research/cot_price_link/chart_data.py (prices + 3-year COT index per group)
  season_board.json  Seasonality/export_board_season.py (seasonal windows)
and from Seasonality/reports: cot_reads.json (COT lean over the 6-month..5-year lookbacks, make_weekly.py rule) and
cross_picks.json (this week's cross picks and the currency read). Commodities are not in cot_reads.json; their lean
uses the 3-year index only. COT does not work for the US stock indices, so their row reads season + valuation only.

Usage: python scheduled/cot_page.py      (after cot_weekly.sh has written the JSON files)
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "out" / "cot"
TEMPLATE = ROOT / ".claude" / "skills" / "cot-page-report" / "template.html"
REPORTS = ROOT / "Seasonality" / "reports"

MAJORS = ["eurusd", "gbpusd", "usdjpy", "usdcad", "audusd", "nzdusd", "usdchf", "dxy", "xauusd", "xagusd", "copper", "usoil",
          "ndx", "us2000", "us500", "us30"]
INDICES = {"ndx", "us2000", "us500", "us30"}
COMMOD = ["natgas", "heatoil", "gasoline", "wheat", "corn", "soybeans", "soymeal", "sugar", "livecattle",
          "feedercattle", "leanhogs"]
LABEL = {"usoil": "USOIL", "natgas": "NAT GAS", "heatoil": "HEAT OIL", "livecattle": "LIVE CATTLE",
         "feedercattle": "FEEDER CATTLE", "leanhogs": "LEAN HOGS"}
PAIR_TERMS = {"usdjpy": "USD/JPY", "usdcad": "USD/CAD", "usdchf": "USD/CHF"}
GROUPS = [("noncommercial", "large_specs", "specs", -1), ("commercial", "commercials", "commercials", 1),
          ("nonreportable", "small_traders", "small traders", -1)]   # mode: commercials followed, the others faded
LOOKAHEAD = 56                                                          # days: "a window starts soon"


def label(k):
    return LABEL.get(k, k.upper())


def word(d):
    return "buy" if d > 0 else "sell"


def fmt_px(x):
    a = abs(x)
    return f"{x:,.0f}" if a >= 1000 else f"{x:.2f}" if a >= 20 else f"{x:.4f}" if a < 5 else f"{x:.3f}"


def pair_direction(d):
    """USDJPY / USDCAD: the yen / CAD futures run against the pair - flip them as the page does on load."""
    if d.get("pair_sign") == -1 and not d.get("cross"):
        c = d["cot"]
        for k in ("noncommercial", "commercial", "nonreportable"):
            c[k] = [None if v is None else 100 - v for v in c[k]]
        for k in ("noncommercial_net", "commercial_net", "nonreportable_net"):
            if c.get(k):
                c[k] = [None if v is None else -v for v in c[k]]
    return d


def in_win(w, t):
    return (t - w["s"] + 365) % 365 <= (w["e"] - w["s"] + 365) % 365


def windows(sb, k, t):
    """Active windows (strongest first) and windows starting within LOOKAHEAD days, as (dir, window, days_to)."""
    ws = (sb.get("markets", {}).get(k) or {}).get("windows", [])
    act = sorted([w for w in ws if in_win(w, t)], key=lambda w: -w["w15"])
    nxt = sorted([(w, (w["s"] - t) % 365) for w in ws if not in_win(w, t) and 0 < (w["s"] - t) % 365 <= LOOKAHEAD],
                 key=lambda x: x[1])
    return act, nxt


def wdir(w):
    return 1 if w["trade"] == "BUY" else -1


def wtxt(w, part="to"):
    span = f"to {w['end']}" if part == "to" else f"from {w['start']}" if part == "from" else f"{w['start']} – {w['end']}"
    return f"{word(wdir(w))} window {span} ({w['w15']}/15)"


def lean_of(k, d, reads):
    """(lean, groups for it): make_weekly's multi-lookback read where it exists, else the 3-year index."""
    r = reads.get(k.upper())
    if r is not None:
        return r["lean"], r["groups_for"]
    votes = []
    for key, _, _, mode in GROUPS:
        v = d["cot"][key][-1]
        if v is not None and (v >= 80 or v <= 20):
            votes.append((1 if v >= 80 else -1) * mode)
    s = sum(votes)
    lean = (s > 0) - (s < 0)
    return lean, sum(1 for v in votes if v == lean) if lean else 0


def stats(d):
    p = d["price"]
    c = p[-1]["c"]
    hi, lo = max(b["h"] for b in p[-52:]), min(b["l"] for b in p[-52:])
    pos = 100 * (c - lo) / (hi - lo) if hi > lo else 50
    chg = 100 * (c / p[-14]["c"] - 1) if len(p) > 14 else 0
    cot = d["cot"]
    idx = {key: cot[key][-1] for key, *_ in GROUPS}
    prev = {key: cot[key][-2] if len(cot[key]) > 1 else None for key, *_ in GROUPS}
    return dict(c=c, pos=pos, chg=chg, idx=idx, prev=prev, net=(cot.get("noncommercial_net") or [None])[-1],
                net_prev=(cot.get("noncommercial_net") or [None, None])[-2])


def extremes(s):
    """Text of the groups at a 3-year extreme, with the pair direction each implies."""
    out = []
    for key, _, name, mode in GROUPS:
        v = s["idx"][key]
        if v is not None and (v >= 80 or v <= 20):
            out.append(f"{name} {v:.0f} ({'crowded long' if v >= 80 else 'crowded short'}"
                       f"{'' if mode > 0 else ', faded'} = {word((1 if v >= 80 else -1) * mode)})")
    return out


def season_part(act, nxt, lean):
    """Verdict, bind-row text and takeaway text of the seasonal side against the COT lean."""
    a = act[0] if act else None
    agree_next = next((w for w, dd in nxt if lean and wdir(w) == lean), None)
    if lean and a:
        verdict = "agree" if wdir(a) == lean else "conflict"
    else:
        verdict = "cot" if lean else "season" if a else "none"
    bits = []
    if a:
        bits.append(wtxt(a))
    if agree_next and (not a or wdir(a) != lean):
        bits.append(f"{wtxt(agree_next, 'from')} agrees" if lean else wtxt(agree_next, "from"))
    elif not a and nxt:
        bits.append(wtxt(nxt[0][0], "from"))
    return verdict, bits


def valuation_of(d):
    va = d.get("valuation")
    if not va or not va.get("avg"):
        return None
    v = next((x for x in reversed(va["avg"]) if x is not None), None)
    return None if v is None else round(v)


def val_word(v):
    return "cheap" if v <= 20 else "rich" if v >= 80 else "neutral"


VERDICT = {"agree": ("agree", "Agree"), "conflict": ("conflict", "Conflict"), "cot": ("one", "COT only"),
           "season": ("one", "Season only"), "none": ("one", "Nothing")}


def market(k, d, sb, reads, t):
    """(bind-row html or None, takeaway html, verdict) for one major / metal / crude / index / commodity."""
    s = stats(d)
    act, nxt = windows(sb, k, t)
    pt = PAIR_TERMS.get(k)
    ix = s["idx"]
    grp = f"specs {ix['noncommercial']:.0f}, commercials {ix['commercial']:.0f}, small traders {ix['nonreportable']:.0f}"
    dspec = (ix["noncommercial"] - s["prev"]["noncommercial"]) if s["prev"]["noncommercial"] is not None else 0
    net = ""
    if s["net"] is not None and s["net_prev"] is not None:
        net = (f"; specs net {s['net'] / 1000:+.0f}K, {(s['net'] - s['net_prev']) / 1000:+.0f}K this week")
    price = (f"Price {fmt_px(s['c'])} sits at {s['pos']:.0f}% of its 52-week range, {s['chg']:+.1f}% in 13 weeks.")
    head = f"In {pt} terms {grp}" if pt else grp[0].upper() + grp[1:]
    head += f" (specs {dspec:+.0f} on the week{net})."

    if k in INDICES:
        v = valuation_of(d)
        verdict, bits = season_part(act, nxt, 0)
        crowd = (f" Specs at {ix['noncommercial']:.0f} are a crowding flag for "
                 f"{'longs' if ix['noncommercial'] >= 80 else 'shorts'} only." if ix["noncommercial"] >= 80
                 or ix["noncommercial"] <= 20 else "")
        vt = f"valuation {v} ({val_word(v)})" if v is not None else "no valuation reading"
        take = (f"{head} COT does not work for indices, so the read is {vt} with the trend.{crowd} {price} "
                f"{'Seasonally: ' + '; '.join(bits) + '.' if bits else 'No seasonal window now or in the next 8 weeks.'}")
        row = "; ".join(bits + [vt]) if bits else vt
        return row[0].upper() + row[1:], take, verdict

    lean, nfor = lean_of(k, d, reads)
    verdict, bits = season_part(act, nxt, lean)
    ext = extremes(s)
    if lean:
        cot = f"COT {word(lean)} ({nfor}/3 groups)"
    elif ext:
        cot = "COT extremes cancel out"
    else:
        cot = "no COT extreme"
    lean_txt = (f"<b>{cot}</b>" + (f": {', '.join(ext)}" if ext else
                                    " from the shorter or longer lookbacks; no group is at a 3-year extreme")
                if lean else f"{cot[0].upper() + cot[1:]}" + (f" ({', '.join(ext)})" if ext else ""))
    season_txt = {
        "agree": "<b>COT and the calendar agree.</b>",
        "conflict": "<b>COT and the calendar disagree</b> for now.",
        "cot": "A COT-only read.",
        "season": "A seasonal-only read.",
        "none": "Nothing to act on yet." if bits else "Nothing to act on.",
    }[verdict]
    take = (f"{head} {lean_txt}. {price} "
            f"{'Seasonally: ' + '; '.join(bits) + '.' if bits else 'No seasonal window now or in the next 8 weeks.'}"
            f" {season_txt}")
    row = ("; ".join([cot] + bits) if lean else "; ".join(bits) or cot)
    if lean and verdict == "agree":
        row = f"{cot} + {'; '.join(bits)}"
    elif lean and verdict == "conflict":
        row = f"{cot} vs {'; '.join(bits)}"
    shown = lean or (act and k not in COMMOD)            # commodities only with a COT lean, as on the hand-built board
    return (row[0].upper() + row[1:] if shown else None), take, verdict


def cross(k, d, pick):
    """Takeaway for a cross pick (the other crosses use the page's own crossTake())."""
    s = stats(d)
    L, b, q = d["cot"]["legs"], d["base"], d["quote"]
    leg = lambda g: f"{b} {L[g][b][-1]:.0f} vs {q} {L[g][q][-1]:.0f}"
    v = {"agree": "COT and season agree", "conflict": "COT against the season", "cot_only": "COT only",
         "season_only": "season only"}.get(pick["verdict"], pick["verdict"])
    return (f"<b>Pick ({pick['dir']}): {v}.</b> Relative specs {s['idx']['noncommercial']:.0f} (legs {leg('noncommercial')}), commercials {s['idx']['commercial']:.0f} (legs {leg('commercial')}). {'; '.join(pick['why'])}. "
            f"Price {fmt_px(s['c'])} at {s['pos']:.0f}% of its 52-week range, {s['chg']:+.1f}% in 13 weeks. "
            "Crosses share legs: read the picks as currency themes, not separate trades.")


def bind_row(k, verdict, text):
    cls, word_ = VERDICT[verdict]
    return (f'      <button class="bind-row" type="button" data-key="{k}"><span class="sym">{label(k)}</span>'
            f'<span class="verdict {cls}">{word_}</span><span>{text}</span></button>')


def main():
    data = json.loads((OUT / "chart_data.json").read_text(encoding="utf-8"))
    sb = json.loads((OUT / "season_board.json").read_text(encoding="utf-8"))
    reads = json.loads((REPORTS / "cot_reads.json").read_text(encoding="utf-8"))["markets"]
    xp = json.loads((REPORTS / "cross_picks.json").read_text(encoding="utf-8"))
    data = {k: pair_direction(v) for k, v in data.items()}
    today = date.today()
    t = (today - date(today.year, 1, 1)).days
    cot_date = date.fromisoformat(data["eurusd"]["cot"]["dates"][-1])
    released = cot_date + timedelta(days=3)

    takes, rows, verdicts = {}, [], {}
    for k in MAJORS + COMMOD:
        if k not in data:
            continue
        row, takes[k], verdicts[k] = market(k, data[k], sb, reads, t)
        if row:
            rows.append((k, verdicts[k], row))
    picks = [p for p in xp["picks"] if p["cross"].lower() in data]
    for p in picks:
        k = p["cross"].lower()
        takes[k] = cross(k, data[k], p)
        verd = {"cot_only": "cot", "season_only": "season"}.get(p["verdict"], p["verdict"])
        rows.append((k, verd, f"{p['dir'].capitalize()}: {'; '.join(p['why'])}"))

    # headline numbers (non-crosses): large specs at a 3-year extreme, COT and season agreeing
    nonx = [k for k in MAJORS + COMMOD if k in data]
    short = [label(k) for k in nonx if data[k]["cot"]["noncommercial"][-1] <= 20]
    long_ = [label(k) for k in nonx if data[k]["cot"]["noncommercial"][-1] >= 80]
    agree = [label(k) for k, v, _ in rows if v == "agree"]
    conflict = [label(k) for k, v, _ in rows if v == "conflict" and k in MAJORS]
    lst = lambda xs: ", ".join(xs) if xs else "none"
    h1 = (f"COT and seasonality agree in {len(agree)} market{'s' * (len(agree) != 1)}"
          + (f" ({', '.join(agree[:4])}{' and more' if len(agree) > 4 else ''})" if agree else "")
          + f"; large specs sit at an extreme in {len(short) + len(long_)}")
    dek = (f"Weekly CFTC positioning for forex, metals, crude, US index and commodity futures (report week of "
           f"{cot_date.strftime('%d %b %Y')}, released {released.strftime('%d %b')}). Large specs crowded short: "
           f"{lst(short)}; crowded long: {lst(long_)}. The 21 FX crosses carry a relative COT reading built from their "
           "two currency futures. Each chart pairs price with the <b style=\"color:var(--ink)\">COT Index</b>, a rolling "
           "156-week percentile of net positioning for large specs, commercials and small traders. Readings ≤20 or ≥80 "
           "are crowded extremes. The text is written by rule from the data every Saturday (scheduled/cot_page.py), "
           "not by hand. Pick a symbol below.")
    cr = xp.get("currency_read", [])
    up = [c["ccy"] for c in cr if c["score"] > 0]
    down = [c["ccy"] for c in reversed(cr) if c["score"] < 0]
    pick_txt = ", ".join(f"<b>{p['cross']} {p['dir']}</b>" for p in picks) or "none"
    commod_rows = [(k, v) for k, v, _ in rows if k in COMMOD]
    bind = (
        '<div class="k">COT × Seasonality this week</div>\n'
        "    <p>COT says <b>when the crowd is stretched</b>; seasonality says <b>when the calendar usually moves</b>. A "
        f"setup is strongest when both point the same way. This week they agree in <b>{lst(agree)}</b>"
        f"{'; among the majors, metals and crude they disagree in ' + lst(conflict) if conflict else ''}. "
        "For the US indices the read is valuation with the trend, not COT.</p>\n"
        f"    <p><b>Crosses:</b> {len(picks)} pick{'s' * (len(picks) != 1)} this week: {pick_txt}. Crosses share legs, so "
        "read them as currency themes, not separate trades. Summed over majors and crosses, the COT leans rank "
        f"<b>{', '.join(up) or 'none'} up</b> and <b>{', '.join(down) or 'none'} down</b>.</p>\n"
        "    <p><b>Commodities:</b> "
        + ("; ".join(f"{label(k)} {VERDICT[v][1].lower()}" for k, v in commod_rows) or "no COT extreme this week")
        + ". Prices are Yahoo's unadjusted front-month futures, so the charts jump at contract rolls, and several "
        "seasonal windows are partly roll effects.</p>\n"
        '    <div class="bind-rows">\n' + "\n".join(bind_row(*r) for r in rows) + "\n    </div>")

    html = TEMPLATE.read_text(encoding="utf-8")
    subs = [
        # anchored: the template's opening comment mentions "<h1>" too
        (r'(?<=<div class="eyebrow">COT Positioning Report</div>\n  )<h1>.*?</h1>', f"<h1>{h1}</h1>"),
        (r'<p class="dek">.*?</p>', f'<p class="dek">{dek}</p>'),
        (r'<div class="k">COT × Seasonality this week</div>.*?<div class="bind-rows">.*?</div>', bind),
        (r"const TAKEAWAYS = \{.*?\n\};", "const TAKEAWAYS = " + json.dumps(takes, indent=1, ensure_ascii=False) + ";"),
        (r"report week ending \d{4}-\d\d-\d\d \(released \d{4}-\d\d-\d\d\)",
         f"report week ending {cot_date} (released {released})"),
    ]
    for pat, new in subs:
        html, n = re.subn(pat, lambda _m: new, html, count=1, flags=re.S)
        if n != 1:
            sys.exit(f"template changed: no match for {pat[:40]}")
    (OUT / "index.html").write_text(html, encoding="utf-8")
    print(f"-> {OUT / 'index.html'}: COT {cot_date}, {len(rows)} bind-rows, {len(takes)} takeaways, "
          f"{len(picks)} cross picks, agree: {lst(agree)}")


if __name__ == "__main__":
    main()
