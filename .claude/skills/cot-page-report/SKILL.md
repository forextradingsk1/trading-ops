---
name: cot-page-report
description: Build or refresh the COT (Commitment of Traders) positioning report as an interactive page/artifact — synced weekly price candles + COT Index oscillator (non-commercial/commercial/non-reportable) + seasonality, for FX majors, metals, crude, US indices AND all 21 FX cross pairs (relative two-leg COT, weekly cross picks), with a symbol switcher flagging crowded extremes. Use whenever the user asks for a COT report "as a page", a COT dashboard/artifact, or references the "COT Extremes Board" — not for a plain-text/markdown COT summary (cot_analysis.py / the cot-analyst agent already cover that directly).
---

# COT page report

This is the proven, browser-verified shape for a COT positioning report published
as an artifact. Built 2026-09-20; a same-day follow-up request ("check the last
candle", "the price axis is stuck") surfaced three more real bugs past the initial
browser check (see the gotchas below) — all fixed and re-verified in-browser before
this skill was written up, so the version in `template.html` now is the hardened
one, not the first-pass one. A version of this was attempted even earlier
(2026-09-18, written straight into the `cot-analyst` agent file)
and did not actually get produced the next time it was asked for — that attempt
described a hand-rolled SVG chart, and lived in a file (`.claude/agents/cot-analyst.md`)
that (a) isn't loaded into the orchestrating session automatically and (b) belongs
to a subagent whose tool list has no `Write`/`Artifact`, so it could never have
built or published the page itself even if invoked. This skill fixes both problems:
it's loaded by name/description into whichever session is doing the work, and the
steps below are written for *that* session (the one with `Write`/`PowerShell`/
`Artifact`) to execute directly — do not delegate the page-building step to the
`cot-analyst` agent; use it (if at all) only for the numeric/price-confluence
analysis that precedes this.

## Weekly refresh — every run updates the majors AND the 21 FX crosses

**Since 2026-10-31 the server builds this board every Saturday 09:30** (`scheduled/cot_weekly.sh` on kaitsu-vm, the
data steps below, then `scheduled/cot_page.py` writes the headline, bind-rows and takeaways by rule) and serves it on
the tailnet: https://kaitsu-vm.tail01a6ac.ts.net:8444/cot/. Use this skill only for a hand-written edition on the
claude.ai artifact. `cot_page.py` finds its slots in `template.html` by regex (the eyebrow + `<h1>`, `<p class="dek">`,
the `.bind` block, `const TAKEAWAYS`, the footer's report week): after editing the template, run it and scp both.

The board is one published artifact, updated in place every week:
**https://claude.ai/artifact/JjQSpuvqfHaPv3y5HavVr9**. Read it first (`Artifact` action `read`),
then publish to that `url`; don't create a new board unless the user asks for one. Run these in order
(the crosses need the Seasonality data, so the Seasonality steps come first):

```
# 1. COT + prices for the Seasonality database (all 7 currency futures; the crosses' COT and candle bodies come from here)
cd Seasonality
python fetch_data.py                 # also rebuilds the 21 cross price files (crosses.write_prices)
python build_cot.py                  # COT track records incl. crosses (build_seasonality.py only yearly, ~30 min)
python make_weekly.py                # weekly outlook + reports/cross_picks.json (cross picks + currency read)
python export_board_season.py        # reports/season_board.json (seasonality for every chip, crosses included)

# 2. Board data: majors/metals/crude/indices + all 21 crosses in ONE file
cd ../strategy-lab/research/cot_price_link
python ../../data/cot_fetcher.py     # refresh the strategy-lab COT cache the majors' lines use
python chart_data.py --symbols eurusd,gbpusd,usdjpy,usdcad,audusd,dxy,xauusd,xagusd,usoil,ndx,us2000,us500,us30,copper,natgas,heatoil,gasoline,wheat,corn,soybeans,soymeal,sugar,livecattle,feedercattle,leanhogs --crosses eurgbp,euraud,eurnzd,eurcad,eurchf,eurjpy,gbpaud,gbpnzd,gbpcad,gbpchf,gbpjpy,audnzd,audcad,audchf,audjpy,nzdcad,nzdchf,nzdjpy,cadchf,cadjpy,chfjpy --weeks 200 --out chart_data.json
```

**Commodity futures (added 2026-10-24):** 12 markets with clean Yahoo daily data (`Seasonality/commodities.py`
`BOARD`: copper, natgas, heatoil, gasoline, wheat, corn, soybeans, soymeal, sugar, livecattle, feedercattle, leanhogs)
are a fourth chip group. Before `chart_data.py`, refresh their COT with
`python ../../data/cot_fetcher.py --symbols copper,natgas,heatoil,gasoline,wheat,corn,soybeans,soymeal,sugar,livecattle,feedercattle,leanhogs --weeks 520`
(the plain `cot_fetcher.py` run covers them too, but only 208 weeks on a first fetch). Their seasonality comes from
`Seasonality/seasonality_commod.db` (built by `python commodities.py`, yearly like build_seasonality.py);
`export_board_season.py` merges it. Prices are Yahoo's UNADJUSTED front month (`HG=F` ...): the candles jump at contract
rolls (hogs, gasoline, natural gas most) and some of those seasonal windows are partly roll effects - say so when a
takeaway leans on one. Spec divergence on them is information only (untested). Write a TAKEAWAYS line for each and add
bind rows for the ones where COT and season agree or conflict. Check all 46 chips in the browser (13 majors / metals / indices + copper in the first group, 21 crosses, 11 energy / grains / softs / meats). Copper is a metal: keep it next to gold and silver, not in the commodity group.

Never drop `--crosses` from that command. Without it the 21 cross chips have no data: `renderChips()` skips
symbols missing from the JSON, so the crosses silently vanish from the board. Check the script's output lists
33 symbols, every one ending on the latest COT report date.

**FX crosses (added 2026-10-19).** The board carries all 21 crosses of EUR, GBP, AUD, NZD, CAD, CHF and JPY:

- COT = relative index from `Seasonality/crosses.py` (50 + (base − quote)/2 of each currency future's
  156-week Williams index, full CFTC history in `Seasonality/data/cot`; the strategy-lab COT cache has no
  CHF/NZD). Run `Seasonality/fetch_data.py` first so those files are current. A cross's JSON entry has
  `"cross": true`, `base`, `quote`, `cot.legs` (both legs per group), and **null** `*_net` / `open_interest`.
  The page's `render()` must not call `.at()` on those nulls; that bug blanked every cross chip on the first publish.
  The stat strip shows the leg indices for crosses instead.
- Candles: **do not use Yahoo cross bars as they are.** Weekly closes can be badly wrong (NZDCAD 0.7295
  between 0.83 weeks), and each download returns different junk. Bodies come from the exact IB-leg synthetic cross
  (`Seasonality/data/prices/<CROSS>.parquet`). Yahoo supplies only the wicks, clipped to the leg bounds
  (`leg_bounds()`). The big wicks left after that are real (Aug 2024 yen carry unwind, Apr 2025 tariffs).
- Chips render in two groups (`group` field on the first symbol of each group). The cross **picks** get
  hand-written `TAKEAWAYS`; the other crosses use the generated `crossTake()` line.
- **The picks come from `Seasonality/reports/cross_picks.json`**, written by `make_weekly.py` with the
  same scoring as the weekly outlook's "Crosses to watch". Don't re-pick by eye. The file holds:
  `picks` (cross, dir, score, verdict = agree / conflict / cot_only / season_only, `why` reasons), every
  cross's lean, group reads and active/next seasonal windows (`crosses`, keyed by uppercase pair code;
  the board key is the lowercase code), and `currency_read` (net COT lean per currency over majors +
  crosses). Map `verdict` to the bind-row class: agree → `verdict agree` "Agree", conflict →
  `verdict conflict` "Conflict", cot_only / season_only → `verdict one` "COT only" / "Season only".
- Take each pick's price, 52-week position and 13-week change from the **board's own** `chart_data.json`
  (last candle close; position from the last 52 candles' high/low). Its candles are the ones the viewer
  sees, and their closes differ slightly from Yahoo's.
- Several picks usually share one currency leg (e.g. all specs-short EUR/GBP/AUD vs mid-range JPY/CHF).
  Say so in the "Crosses:" paragraph: one theme, not N trades, and name the best-supported picks.

`usoil` (WTI crude, added 2026-10-05) has no MT5 export. Its candles are Yahoo `CL=F` only,
and `chart_data.py` pulls 5y of Yahoo history for symbols that aren't in `PRICE_FILES`, so the
price pane still covers the full 200-week window. Its COT contract is CFTC `067651`
("WTI-PHYSICAL", renamed from "CRUDE OIL, LIGHT SWEET"). Add a `usoil` entry to `SYMBOLS`/`TAKEAWAYS`
in the page.

`chart_data.py` is the canonical data source for this page — don't re-derive the
rolling COT index or price history in a one-off script; extend `chart_data.py`
instead if the page needs another field (that's how `open_interest` and the raw
net-position arrays got added). It:

- refreshes real daily price history per symbol (`cache_yahoo_daily`) and builds
  continuous weekly OHLC via `extended_weekly_bars` (old MT5 export + real Yahoo
  daily, no gap — Yahoo tickers, including the `GC=F`/`SI=F` proxies for XAU/XAG,
  are already mapped in `pivot_reaction_study.PRICE_FILES`/`YAHOO_TICKERS`, no need
  to guess or 404 on `XAUUSD=X` again)
- recomputes the 156-week rolling COT-index percentile **week-by-week across the
  whole cached history**, not just the latest reading (`cot_analysis.py` only gives
  you the latest — wrong tool for a chart line)
- emits, per symbol: `{name, cftc_name, pair_sign, lookback, weeks_cached, price:
  [{t,o,h,l,c}...], cot: {dates, open_interest, noncommercial_net, commercial_net,
  nonreportable_net, noncommercial, commercial, nonreportable}}` — `template.html`
  in this skill directory consumes exactly this shape, unchanged. The JSON stays in
  CFTC futures terms (USDJPY / USDCAD = yen / CAD futures, `pair_sign` −1); the page itself
  flips those two into the pair's direction on load (`toPairDirection()`, see gotchas), so
  never pre-flip them in `chart_data.py` or they would be flipped twice.

**Spec divergence marks (added 2026-10-22).** `chart_data.py` adds `divergences` per COT symbol (not crosses):
large-spec divergence episodes from `Seasonality/cot_divergence.py`, the ONE rule shared with the weekly COT
outlook (`make_weekly.py`) and the episode study (`strategy-lab/strategies/weekly_sd_zones/cot_divergence_events.py`).
Values are already in the pair's direction - do not run them through `toPairDirection`. The page shows it as TEXT only - a note under the takeaway with the latest episode and the tested record. Lines and
markers on the panes were removed 2026-10-22 (they did not sit right on the charts, e.g. XAG). Change the rule only in `cot_divergence.py`. Not drawn for the US stock indices (`divergences` is null there): COT does not work for indices (OTC slide 27, rates drive them), and the page says so. DXY (ICE `098662`, Yahoo `DX-Y.NYB`) was added to the board 2026-10-22; its seasonality is already in `season_board.json`.

**Valuation line (added 2026-10-22).** `chart_data.py` adds `valuation` for the US stock indices only
(`valuation_at`; null elsewhere): `Seasonality/valuation.py`, the ONE rule shared with the weekly outlook - the index's
13-week % change (OTC slide 28: 13-week cycle on the weekly chart) minus that of the 10-y T-note (ZN), gold and DXY,
0-100 over 156 weeks, averaged, sampled at the candle weeks (Monday labels). Slide 28: valuation applies to stocks and
equity indices only, used with the trend (cheap = buy the correction); exp53 found no effect for FX / metals / oil, so
it is not shown there. Drawn dotted in the bottom quarter of the PRICE pane on its own overlay scale `val` (fixed
0-100, dashed 20 / 80 guides; the candle scale gets a 27% bottom margin while it is shown) - it must use the candle
times, or it adds extra points to the price time axis. Note under the chart. ZN (Yahoo ZN=F) is cached by valuation.py
in `Seasonality/data/prices/ZN.parquet`. Index takeaways must not lean on COT (it does not work for indices).

**Seasonality pane (added 2026-10-11, reworked 2026-10-12).** Under the COT pane there is a
third lightweight-charts pane on the SAME time axis as price and COT. The user asked for it to
"match the other charts", and the first version, a separate Jan–Dec SVG strip, did not. The pane
shows the 15-year average % path (`path15d`, daily) laid over every calendar year at the price
bars' dates. It restarts at 0 each 1 Jan; the Dec→Jan jump is hidden with transparent per-point
colours. Seasonal windows are drawn as solid BUY/SELL bands, and the window instance in play now
is brighter. A "now" marker sits on the current week. Crosshair and visible range are synced across
all 3 panes, and every pane has the same `rightPriceScale.minimumWidth` so the plot areas line up.
Below the legend, a readout gives Now / Next / where the hovered week (or this week) sits in the cycle.
All panes also extend `FUTURE_WEEKS` (5) of whitespace past their last bar, so the seasonal path
shows ~a month ahead as a dashed line. The user asked for this. Gotchas hit while building it:
- Window shading as a histogram draws thin stripes with gaps. Whitespace points do NOT break an
  area fill in 4.1.3: the band flooded the whole pane. What works is one area series at value 1
  on every bar with per-point `topColor`/`bottomColor`, transparent outside windows.
- Add future space as whitespace data points (`{time}`) on the candle and COT series, not
  `rightOffset`, so `setVisibleRange` by real dates keeps working and the panes stay aligned.
- A pane that starts `hidden` is created at 0 width. Call `resizeAll()` when un-hiding it
  (gold, silver, crude and the US indices were added to the database 2026-10-17, so every board symbol now has the pane).
Its data comes from the Seasonality database, not `chart_data.py`:

```
cd Seasonality
python export_board_season.py        # -> reports/season_board.json
```

Publish `season_board.json` alongside `chart_data.json` (in `files`). The page fetches it
optionally: if it's missing, the pane and readout stay hidden. Symbols that aren't in the database
(XAU, XAG, USOIL, indices) hide the pane and show a one-line "not in the seasonality database yet" note.
The page needs `path15d`, which the export has written since 2026-10-12. An older
`season_board.json` without it hides the pane, so re-run the export.
The windows themselves change only when `build_seasonality.py` is re-run (yearly), but the export is
cheap, so the weekly refresh above runs it every time.

**FX dealer ranking (added 2026-10-26).** A section under the chart, `#dealer-sec`, filled from `dealer_rank.json`
(fetched optionally; missing = section hidden). In currency futures nobody hedges production: commercials / dealers are
the market makers on the other side of the trend-following funds, so currency COT is positioning, not hedging (the
legend says "Commercial (hedgers; dealers in FX)"; method notes "COT in FX" and "FX dealer ranking"). The rule (tested in
`strategy-lab/research/cot_fx_tff/dealer_rank.py`): each Friday rank EUR GBP AUD NZD JPY CAD CHF by the dealers'
156-week index (CFTC Traders in Financial Futures), long the top 2 / short the bottom 2 vs USD, 1/vol sized, ~10% vol,
held a week; weekly paper diary since 2026-08-01. Run before publishing (fetches TFF + FRED 3-month rates itself):

```
cd strategy-lab
python strategies/cot_fx_rank/dealer_rank_live.py    # -> strategies/cot_fx_rank/live/dealer_rank.json, diary.csv, diary.md
```

When writing FX takeaways, describe commercials as dealers against the trend crowd, not as smart-money hedgers; the
section's crosses (top vs bottom currency) are the COT-favoured crosses of the week. The morning task reruns the script
on weekdays (diary files only); the board shows it after each weekly publish.

If the cached history for a symbol is short, first run
`python ../../data/cot_fetcher.py --symbols <syms> --weeks 500` to backfill (the
CFTC Socrata endpoint has decades of history; there's no reason to be limited to
the fetcher's 208-week default when a chart wants more scrollback).

## Building the page

1. Copy `template.html` (in this skill's directory) as the starting point. It is the live
   board as browser-verified on 2026-10-19, with the working chart wiring, both light/dark
   themes, the grouped chip switcher, the cross branch in `render()` and the COT × Seasonality
   summary. Do not rebuild the chart plumbing from scratch each time. Its text is the
   13 Oct 2026 week's: rewrite all of it.
2. Edit only the content that's specific to this run:
   - `SYMBOLS` array — label/sub per symbol, order = chip order. Keep all 21 crosses (and
     their `group` label on `eurgbp`); only add or remove majors deliberately.
   - `TAKEAWAYS` — one sentence per major/metal/index **and per cross pick**, written fresh
     from the actual current numbers and price position (52w range, divergence vs.
     positioning). Never carry over old copy verbatim, and delete last week's pick entries for
     crosses that are no longer picks (otherwise they show stale text instead of `crossTake()`).
     **USDJPY and USDCAD in pair terms**: the chart shows 100 − the yen / CAD futures index, so
     quote that number (e.g. yen-futures specs 65 → "specs 35 in USD/JPY terms") and say what the
     group holds in pair terms ("net long 50K yen = short USD/JPY"). A sentence written from the
     raw `chart_data.json` value would contradict the chart under it.
   - The `h1`/`dek` headline — should name however many symbols are actually at an
     extreme this run, not always "three"
   - The `.bind` section: the COT × Seasonality paragraph and one bind-row per major, then
     the **"Crosses:" paragraph** (the picks' common theme + the currency read from
     `cross_picks.json`) and **one bind-row per cross pick** (`data-key` = lowercase cross).
   - The footer's report-week date.
3. Publish the HTML via the `Artifact` tool with `url` = the board link above, and publish
   `chart_data.json`, `season_board.json` **and** `dealer_rank.json` alongside it via the `files` parameter
   (`{"chart_data.json": "<path>", "season_board.json": "<Seasonality/reports/season_board.json>",
   "dealer_rank.json": "<strategy-lab/strategies/cot_fx_rank/live/dealer_rank.json>"}`;
   the keys must match the filenames the page `fetch()`es). Don't inline the JSON (~1 MB with
   the crosses) into the HTML `<script>` tag.
4. **Verify in a real browser before calling it done — and don't stop at one
   symbol.** This page loads an external charting library and fetches a same-origin
   JSON file at runtime, both of which fail silently if something's off (wrong CDN
   version, JSON path mismatch, locale-dependent axis labels). Worse, some bugs only
   show up on symbols with unusual data shape (e.g. a shorter price history than the
   others) — the first pass of this page checked only EURUSD and USDJPY and shipped
   clean, then broke on XAUUSD/others once a real user clicked through them. Use the
   `claude-in-chrome` tools: navigate to the published URL, screenshot it, then
   click through EVERY symbol chip at least once (not just one or two), watching
   for axis rescale, pane alignment, and console errors each time — read the actual
   error text/stack (surfacing it in the page DOM works when `read_console_messages`
   can't see inside the artifact's sandboxed iframe; see gotchas). Do not report the
   page as done from reading the HTML source alone, and do not report it done after
   checking only the symbol(s) you happened to build it against. **All 33 chips**:
   12 majors/metals/indices and 21 crosses. On every cross check that the board
   switches (a cross that doesn't switch means `render()` threw), the stat strip shows
   leg indices, the candles have no isolated spikes, and the seasonality pane is
   present. Then click one major after a cross to confirm the normal stat labels come
   back, and click a cross bind-row to confirm it jumps to that cross. On **USDJPY and
   USDCAD** check the sub-label reads "shown as USD vs JPY / CAD", the net position has the
   opposite sign of the raw CFTC number, and the large-spec line moves WITH the candles
   (e.g. USDJPY specs near their top at the July 2024 high, falling with price after it).

## Known gotchas (already hit and fixed once — don't re-hit them)

- **USDJPY / USDCAD lines are shown in the PAIR's direction (fixed 2026-10-20).** Their CFTC contracts are the yen
  and Canadian-dollar futures, so the raw index runs against the candles (specs long yen = bearish USDJPY); until
  then the board plotted it raw and the lines looked reversed next to price. `toPairDirection()` in
  `template.html` flips every `pair_sign == -1` symbol on load (index 100 − x, nets negated), so chips, badge,
  stat strip and lines all read "high = most long USD vs JPY / CAD". Write the TAKEAWAYS for these two in pair
  terms (e.g. "specs 35 in USD/JPY terms, net long 50K yen"), never in futures terms.

- **Chart library**: `lightweight-charts@4.1.3` standalone build from
  `cdn.jsdelivr.net/npm/` (the only CDN host the artifact CSP allows for scripts
  besides cdnjs). Pin the version.
- **Locale**: lightweight-charts' default time-axis formatting follows the
  *viewer's browser locale*, not a fixed one — without `localization: { locale:
  'en-US' }` in the chart options, month labels can render in whatever language the
  rendering browser is set to (hit this: Finnish month abbreviations appeared
  un-asked-for). Always pin it.
- **Right-axis label collision**: a line series' own last-value label
  (`lastValueVisible`, on by default) collides with the manually-drawn 20/50/80
  threshold `createPriceLine` labels. Set `lastValueVisible:false` on the three COT
  lines; let the threshold lines own that space.
- **`createPriceLine`'s `title` isn't an axis-only label — don't give it descriptive
  text.** A price line's label pill (when `title` is set) is drawn intruding
  LEFTWARD from the axis INTO the plot area, sized to the title text, not confined
  to the axis gutter. `title: '80 · crowded long'` was wide enough to sit directly
  on top of the three COT-index lines right at the current-reading edge — reported
  as "the labels block the lines." Fix: omit `title` entirely (keep
  `axisLabelVisible: true`, which still shows the plain "80.00"/"50.00"/"20.00"
  number, confined to the axis gutter, no pill overlay). Move the crowded-long/short
  meaning into the legend caption text instead (`template.html`'s "20 short · 50 mid
  · 80 long").
- **Fixed 0–100 scale**: the COT-index pane must not autoscale to the visible
  data's own min/max (that would make a mid-range reading look like it's at the
  edge). Use `series.applyOptions({ autoscaleInfoProvider: () => ({ priceRange: {
  minValue: -20, maxValue: 120 } }) })` on each of the three lines — the -20/120
  padding (not 0/100 exactly) matches how TradingView's own COT Index indicator
  renders it and leaves headroom above/below the threshold lines.
- **Two charts, one time scale — sync by DATE, not bar-index.** The price series
  (MT5+Yahoo splice) and the COT series can have very different bar counts once
  `chart_data.py --weeks` asks for more history than one symbol's MT5 export
  actually has (seen: 500 COT weeks vs. 235 price weeks for most symbols). Syncing
  via `subscribeVisibleLogicalRangeChange`/`setVisibleLogicalRange` (bar-index)
  literally put the two panes years apart when tried — index N-back means a
  different calendar date in a 235-bar array than in a 500-bar one. Use
  `subscribeVisibleTimeRangeChange`/`setVisibleRange` (real dates) instead, in both
  the initial-view code and the cross-chart sync listeners — `template.html` does
  this throughout. The one bar-index-does-work claim from the first version of this
  note was wrong; don't revert to it.
- **The `syncing` reentrancy guard must wrap the `setData()` calls too, not just the
  final `setVisibleRange()` calls.** `setData()` on either series can itself fire a
  synchronous visible-range-changed event mid-update; if the guard flag is only set
  around the later explicit range calls, that internal event fires unguarded against
  the OTHER chart's still-mid-update state and throws a hard `"Value is null"` from
  inside lightweight-charts (blanks the whole board, not just the chart). Set
  `syncing = true` before the first `setData()` call and only clear it after every
  `setVisibleRange()` call for that render pass has run — `template.html`'s `render()`
  does this.
- **Each chart's `to` in `setVisibleRange` must be that chart's OWN last real bar's
  date**, not a shared date borrowed from the other series — candle bars and COT
  report dates fall on different weekdays (price bars ~Monday, COT reports Tuesday),
  and asking a chart for a `to` date past its own last actual bar is another way to
  hit the `"Value is null"` crash. Wrap both calls in `try/catch` regardless as a
  last-resort safety net — a bad zoom request should never blank the whole board.
- **Force `priceScale('right').applyOptions({ autoScale: true })` before every
  `setData()` on the candle series.** If a viewer ever drags the right price axis
  (a default-enabled interaction), lightweight-charts locks that scale to a fixed
  manual range; the next symbol switch to a wildly different magnitude (EURUSD ~1.1
  → XAUUSD ~4000+) then silently keeps rendering at the old range instead of
  rescaling. Cheap to always reset, so just always reset it.
- **Dataviz skill color rules, applied**: run the two colored candlestick states
  and the three COT-index line colors past `dataviz`'s
  `scripts/validate_palette.js` if you change any of them — `template.html`
  currently uses plain solid up/down candle colors (TradingView's own
  `#26a69a`/`#ef5350` convention) rather than the hollow/filled shape-encoding the
  2026-09-18 note called for; that note is correct that color-only up/down fails
  the CVD check on its own, but the candles sit in their own pane next to a
  three-line legend, not interleaved with categorical marks, so the failure mode
  (confusing candle color with series identity) doesn't actually arise here. Revisit
  the hollow/filled encoding if this page ever needs to pass a strict accessibility
  bar, but don't block shipping on it.
- **Stat-tile numbers vs. table numbers**: `font-variant-numeric: tabular-nums`
  belongs on repeating table/column values, not stat-tile card values (proportional
  figures there) — see `dataviz`'s `marks-and-anatomy.md` if this page grows more
  numeric displays.
- **Mouse-wheel zoom is off, on purpose.** lightweight-charts' default
  `handleScale`/`handleScroll` (shorthand `true`) binds the wheel to zoom — but this
  chart is embedded inline in a long-scrolling report page, not a full-viewport app.
  With wheel-zoom on, an ordinary scroll-down gesture over the chart area (a reader
  just trying to keep reading the page) hijacks the wheel event to zoom in instead,
  and there's no equally-natural "scroll up to zoom out" mental model, so it reads as
  "zooms in uncontrollably and won't zoom out." Fix: pass the detailed object forms,
  not the `true` shorthand — `handleScroll: { mouseWheel: false, pressedMouseMove:
  true, horzTouchDrag: true, vertTouchDrag: false }` and `handleScale: { mouseWheel:
  false, pinch: true, axisPressedMouseMove: { time: true, price: true } }`. Deliberate
  zoom still works via drag-an-axis or pinch (touch); a "Reset view" button
  (`resetZoom()` in `template.html`, re-runs the same default-window logic as the
  initial render) is the one-click way out of any drag/pinch zoom that goes too far —
  ship it, don't rely on the viewer finding a way back on their own.
- **Weekly candle construction (upstream of this page, in `live_quote_logger.py` /
  `pivot_reaction_study.py`) had a real week-boundary bug, fixed 2026-09-20.** Yahoo's
  FX daily bars are dated Sun-Thu, not Mon-Fri — each label is one calendar day
  *behind* the real session it represents (Sunday's bar is really Monday's session,
  Thursday's is really Friday's). The old `_week_start()`/`week_start()` computed
  `dt - timedelta(days=dt.weekday())`, which sends a Sunday-dated bar (`weekday()==6`)
  *backward* 6 days into the previous week's bucket instead of forward 1 day into the
  week it actually starts. Symptom that surfaced this: the most recent weekly candle
  looked like an outlier-sized move, because its real Monday open had been stolen by
  the *previous* week's close. Confirmed by checking the previous week's bucket: its
  low/close matched the "Sunday" row's values verbatim. Fixed by special-casing
  Sunday to roll forward instead of back — both functions now do this consistently.
  If a future refactor touches either file's week-bucketing, keep this fix; don't
  reintroduce the naive `dt - timedelta(days=dt.weekday())` for data that can contain
  Sunday-dated rows.

- **Synced crosshair across the two panes** (requested after shipping: "extend the
  vertical line to the COT chart too, easier to align peaks") uses
  `chart.subscribeCrosshairMove()` + `chart.setCrosshairPosition(price, time,
  series)` / `chart.clearCrosshairPosition()` — the library's own documented
  pattern for this. Same two traps as the visible-range sync: `param.time` can come
  back as a `{year,month,day}` object instead of the original string (re-stringify
  before comparing), and the source's exact time usually isn't a real bar on the
  OTHER chart (price vs. COT report weekdays differ again) — snap to the nearest
  real bar time in the target's own date array first, the same way
  `applyDefaultView()` does for ranges, or `setCrosshairPosition` can throw. Guard
  re-entrancy with a separate boolean (don't reuse the range-sync `syncing` flag —
  they're independent event streams and mixing them can suppress one incorrectly).
- **Testing this in a browser-automation session**: a plain "hover" tool action may
  not dispatch anything the chart's canvas actually registers (confirmed: zero
  effect, repeatedly, across multiple attempts) — a screenshot taken right after a
  bare hover call is not proof the feature is broken. `left_click_drag` with a
  *small* start→end delta inside the plot (not on an axis) reliably fires real
  mousemove events and is the dependable way to test hover-driven behavior (crosshair,
  tooltips) through this tooling. If something still seems not to fire, add a
  temporary visible DOM element (not `console.log`, not `document.title` — the
  artifact is a cross-origin iframe, so neither reaches the outer page or its
  console) that stamps event data on every callback invocation; that's how the
  crosshair sync above was actually confirmed working, after the debug element
  landed at `position:fixed;top:0;left:0` *inside the iframe's own viewport*, which
  is lower and further left on screen than it looks like it should be — check
  there, not the outer browser chrome, before concluding a handler never fires.
- **Clicks can scroll the page under you during browser testing** (seen 2026-10-05):
  a batch of chip clicks at fixed coordinates silently missed after the first click
  scrolled the artifact iframe, so later clicks landed on the chart instead and it
  looked like "some chips don't switch." Take a fresh screenshot before each chip click
  (or after any click that might scroll) instead of reusing coordinates from one
  screenshot for the whole row.
- **`read_console_messages` can't see errors thrown inside the artifact.** The
  published page renders in a cross-origin sandboxed iframe; the console-reading
  browser tool only captures the top `claude.ai` frame, so a `console.error` (or an
  uncaught exception) inside the artifact's own script never shows up there, no
  matter how long you wait or how many times you reload. To actually see a page
  error, write it into the DOM instead (e.g. the `.catch()` handler already sets
  `#b-take`'s text to the error) and read it via a screenshot/zoom, or temporarily
  make the `.catch()` handler include `err.stack` in that DOM text.

## What "done" looks like

A COT × Seasonality summary up top (a paragraph and one clickable row per major, then a
"Crosses:" paragraph with the week's cross picks and currency read, one row per pick), then
two groups of symbol chips (majors/metals/crude/indices, then all 21 FX crosses), each chip
colored by current extreme state, a chart card
below showing the selected symbol's weekly candles synced above its three-line COT
Index oscillator with 20/50/80 reference lines and a synced crosshair (hovering
either pane draws the vertical line on both, for lining up peaks), a third
seasonality pane on the same time axis for FX/DXY (BUY/SELL bands, 15-year path,
"now" marker, hidden for symbols not in the seasonality database), all panes
extending 5 weeks past the last bar with the seasonal path dashed into that space,
a Now / Next / at-cursor seasonality readout, a legend with a
"Reset view" button,
a compact stat strip (net position, WoW Δ, COT index, open interest; for a cross, the
base · quote leg index per group plus the relative index), a one-sentence
takeaway (hand-written for majors and cross picks, generated for other crosses), and a
methodology footnote (COT index definition, extreme threshold, the
USDJPY/USDCAD direction note: shown in the pair's direction, high = most long USD, how a cross's COT and candles are built). Mouse-wheel over the chart should scroll the page like
any other content, not zoom it. See `template.html` for the exact structure — reuse
it rather than reinventing the layout each time.
