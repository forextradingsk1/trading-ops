---
name: gold-fvg
description: Run the gold 4h FVG paper tracker (gold futures, 4h trend from the protected pivot, with-trend 4h fair value gaps entered on a 15-minute sweep and close back, ATR stop, breakeven at 1R, 3R target) - refresh the data, list the live gaps, update the paper diary and publish the HTML page. Use when the user asks for the gold tracker, gold FVG / gap setups, the gold diary or page, or to run / refresh it.
---

# Gold FVG tracker

Runs the rule tested in `strategy-lab/strategies/trend4h` (`RESULTS.md`; research: `structure.py`, `fvg.py`,
`gold_stops.py`). In short:
- 4h trend (`structure.py`, swings of 5 candles each side): the protected low / high is the pullback pivot that started
  the leg which broke the trend's last major swing; a 4h close through it changes the trend. Pine version for the
  user's chart: `strategies/trend4h/structure_trend.pine`.
- With-trend 4h fair value gaps (3 candles, candle 3 clear of candle 1). A gap lives until a 15m close beyond its far
  edge, a trend change, 10 days, or its trade.
- Entry A: after price reaches the gap, a 15m candle takes out the last 15m swing high (sells; swing low for buys) and a
  15m candle closes back below it -> enter at that close. Stop = the extreme since the touch + 1 tick + 0.5 x ATR14(4h);
  stop to breakeven at +1R; target 3R; max 20 days; one trade at a time.
- Backtest micro gold 2021 - 2026-10-09: 460 trades, PF 1.45, Sharpe 1.05, max DD -13.5 %, +0.21R / trade, every year
  positive; dev half 2 alone below the lab gates (PF 1.25, Sharpe 0.56); ES / NQ no edge; longs +0.31R, shorts +0.11R.

- Daily trend tag (since 2026-11-13, tag only, the rule takes every signal): `daily_with` on gaps and trades = daily
  EMA20 on the trade's side of the daily EMA50 at the last finished daily candle when price reaches the gap. `shadow` in
  latest.json = the same diary without the against trades. Study: `gold_ma_fvg.py`, `gold_ma_bands.py` (RESULTS.md):
  live rule with the daily trend 377 signals +0.28R, against 212 signals -0.04R; entry methods and distance to the
  20 / 50 MAs gave nothing.

## Run

From `C:\Users\kaipi\OneDrive\Tradingview-claude\strategy-lab`:

```
python strategies/trend4h/live_gold.py     # -> strategies/trend4h/live/latest.json, note.json, diary.csv, diary.md
```

- Data: `data/mgc/1_min.parquet` (micro gold, volume roll, ends 2026-10-09) + Yahoo GC=F after it: 1-minute for the last
  8 days, else 5-minute, cached in `live/yahoo_1m.parquet` / `yahoo_5m.parquet` (the cache keeps the history growing; a
  gap of more than 60 days without a run cannot be refilled from Yahoo). Report the "gold data ... to" line.
- Only finished 4h / 15m candles count. The diary (since 2026-09-01) is rebuilt every run; mention it if an earlier
  trade changes.
- Automation: `scheduled/morning_update.ps1` runs it and publishes the page every weekday morning; the 15-minute
  `scheduled/price_watcher.py` runs it every 15 minutes and sends Telegram messages for: price in a live gap, a new
  entry, stop to breakeven, a closed trade (only events of the last 2 days).

## Build and publish the page

1. Copy this skill's `template.html` to the scratchpad as `gold/index.html` and `live/latest.json` next to it as
   `gold/gold.json`.
2. Replace `RUN_NOTE` (the `<p class="note" id="runnote">` tag) with one or two plain sentences from `live/note.json`:
   the 4h trend and its protected level, live gaps and what the 15m chart needs next, the open trade, recent results,
   the paper balance.
3. Publish with the Artifact tool: `file_path` = the HTML, `files` = `{"gold.json": "<path>"}`, same artifact every run.
   Report URL: https://claude.ai/artifact/Ln5razxtgJxBBtaTnzBw2U (title "Gold FVG Tracker", icon "chart").
4. Verify in the browser (claude-in-chrome): headline and strip filled, 4h chart with the trend line and entry arrows,
   gap table (or its empty text), opening a diary entry draws its 15m chart.

## Reply to the user

Short: 4h trend and protected level, live gaps (side, range, step, distance), the open trade (entry, stop, breakeven,
target, R now), new / closed trades, the account (balance, return, max drawdown), the data date and the page link.
Remind that it is a paper log of fixed rules, gold only, and that the GC=F front month can differ a little from GC1!.

## Gotchas

- lightweight-charts 4.1.3 from jsDelivr; price lines without `title`; `localization.locale = 'en-US'`; mouse-wheel zoom
  off; the trend-line series has `autoscaleInfoProvider: () => null` so old protected levels do not squash the candles.
  Candle times are New York wall-clock sent as UTC.
- `fvg.run(..., live=True)` is the same code as the research (entries identical to the backtest up to 2026-10-09);
  change rules there and in RESULTS.md, never in the page or the tracker.
