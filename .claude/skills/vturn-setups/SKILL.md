---
name: vturn-setups
description: Refresh and publish the V-Turn Tracker page (V-turn longs on 21 FX crosses, US indices, DXY, oil products - setups by stage, charts, paper diary; plus the base-breakout 1h EMA20 pullback longs on the crosses, same page). Use when the user asks for the V-turn setups, the V-turn tracker / diary, or to run / refresh the V-turn agent.
---

# V-Turn Tracker

Rule and research: `strategy-lab/strategies/base_breakout` (`README.md`, `RESULTS.md`). The diary script is the only
source of numbers; never re-implement the rule here or in the page.

## Run
```
cd strategy-lab/strategies/base_breakout
python vturn_live.py            # -> live/latest.json, diary.csv, diary.md, stages.json, note.json
python pullback_live.py         # -> live/pullback.json, pb_diary.csv, pb_diary.md, pb_stages.json; adds "pullback" to note.json
```
The pullback needs 1h cross data: `python data/fetch_dukascopy_h1.py <crosses>` from strategy-lab (new days only after the
first backfill from 2025-01; it never writes 1d_duka.parquet).
Data first if it is not fresh (the morning task does both): `Seasonality/fetch_data.py` (indices, DXY, oil) and
`strategy-lab/data/fetch_dukascopy.py` for the 21 crosses (4 parallel groups). The script prints "stale: none" when
every market ends on the last finished weekday.

Stages per market: 4 enter next open (confirmed at the last close), 3 V low in (a 40-day low after a >= 4 ATR fall in
the last 5 days; needs a close >= low + 2 ATR by the deadline, low not broken), 2 brewing (>= 3 ATR fall into the
40-day low within 10 days, close <= 1 ATR above it - the early warning), 1 quiet. `alerts` = stage went up since the
last run (`live/stages.json`); the morning task shows them as a Windows notification.

Base pullback (pullback_live.py, research in RESULTS.md "Base breakout + 1h MA20/50/100 stack pullback" and after):
daily base at the lows breaks out; for 10 days a limit at the 1h EMA20 while EMA20 > 50 > 100; cancelled by a 1h
close back inside the base; stop base top - 0.25 daily ATR; 2R. Stages: 3 limit live (the level moves every hour),
2 base armed (breakout level and distance), 1 quiet. Own paper account; often the same bet as the V-turn longs.

## Publish
1. Copy `template.html` (this folder) to the scratchpad as `vturn/index.html`, `live/latest.json` next to it as
   `vturn/vturn.json` and `live/pullback.json` as `vturn/pullback.json`.
2. Replace `RUN_NOTE` (the p tag with id runnote) with one or two plain sentences: what to enter at the next open,
   markets at a V low with the close needed and the deadline, brewing markets, whether several share one currency
   (one bet, the diary sizes them down), the paper balance; then the pullback: live limits, armed bases, open trades, its balance.
3. Artifact publish: `file_path` = the HTML, `files` = `{"vturn.json": "<path>", "pullback.json": "<path>"}`,
   url https://claude.ai/artifact/NnGNc3L6e4VTMBCgqLaPqM (title "V-Turn Tracker"; first publish needed icon "chart").
4. Check it in the browser once: headline, alert strip, stage chips, setup rows switch the chart (V low / stop / close
   needed lines), diary and all-markets grid render.

## Reply
Short: enter-next-open setups (market, stop), V lows (close needed, deadline, ATR to go), brewing, shared-currency
clusters, new diary trades and closed results, account, the link. Paper log of fixed rules; ~70 trades a year in the
backtest, most go 0.4R+ against before they work.

TradingView: indicator "Base Breakout Detector" shows V▲ on the confirmation day and has three alert() calls
(brewing, V low in, confirmed); one alert per symbol on a daily chart, condition "Any alert() function call".
