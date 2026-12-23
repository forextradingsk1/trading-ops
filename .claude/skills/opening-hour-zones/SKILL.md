---
name: opening-hour-zones
description: Run the Opening Hour zones strategy (NQ / ES futures, 15-minute zones formed 08:00-11:00 New York, traded on a later-day revisit with the daily trend) - refresh the data from the strategy-lab remote, list the armed zones, update the paper trade diary and publish the HTML report. Use when the user asks for the opening hour / Globex zones, NQ or ES zone setups, the opening hour diary or report, or to run / refresh this agent.
---

# Opening Hour zones agent

Runs the rule tested in `strategy-lab/strategies/globex-trap` (rules: `OPENING_HOUR_RULES.md`; research:
`opening_hour2.py`, `opening_hour3.py`, `CONCLUSIONS.md`). In short:
- 15-minute zone whose whole base forms 08:00-11:00 New York (base candles: body <= half their range; departure:
  a close >= 0.5 ATR beyond the base within 2 candles); limit at the base's body edge, stop 0.33 x zone width
  beyond the wick extreme, target 2R.
- Away from the pivot: the ±8-candle swing extreme lies more than 1/3 width beyond the far edge (a base inside a
  move). Zones at the pivot were break-even.
- First touch only, on a LATER New York day, within 7 days, with the daily trend (prior session close vs EMA20).
  Fill needs a 1-tick trade-through.
- One area, one zone: a new zone overlapping an older fresh zone on the same side is dropped; one open trade per
  side per market.
- NQ + ES only (YM / RTY had no edge). Backtest 2021 - Oct 2026: 525 trades, 42.1%, +0.22R net per trade, +116R,
  max drawdown 19R; Aug - Oct 2026 out-of-sample +0.63R (27 trades).

The server paper-trades the same rules; this agent is the readout: armed zones for the next sessions, the paper
diary since 2026-08-01 and the HTML report. The TradingView indicator "Opening Hour Zones" (on the user's account,
Pine source kept locally) draws the same zones.

## Run sequence

From `C:\Users\kaipi\OneDrive\Tradingview-claude\strategy-lab`:

```
git pull origin master                                 # code
python strategies/globex-trap/sync_data_feed.py        # newest NQ / ES 1-minute data from origin/data-feed
python strategies/globex-trap/live_opening_hour.py     # -> strategies/globex-trap/live/latest.json, diary.csv/.md/.xlsx
```

- The data are `data/nq/1_min.parquet` and `data/es/1_min.parquet` (UTC, IBKR continuous front month, large
  contracts, roll a week before expiry). The server (cron Mon-Fri 21:35 / 22:35 UTC, after the 17:00 ET close)
  pushes one file per CME session to the **`data-feed`** branch: `data/{nq,es}/1min_daily/YYYY-MM-DD.parquet`
  (22:00 UTC the evening before to 20:59, same columns). `sync_data_feed.py` appends the bars after the local end
  (no branch merge), after checking that overlapping files agree and that the feed has no hole (> 4 days) -
  otherwise it keeps the local file and prints why. Report its output. The scanner prints "data to ..." per market: a market more than 3 days behind is
  listed as stale. The synced files show as modified on master; do not commit them unless the user asks.
- Do not commit local changes on top of an unpulled master; pull first. Commit / push only when the user asks.
- The diary is rebuilt from the data on every run (the rules are fixed), so a data correction can change past
  trades - mention it if the trade count of an earlier day changes. `--since` changes the diary start (state.json).

## Build and publish the report

1. Copy this skill's `template.html` to the scratchpad as `opening-hour/index.html` and
   `strategies/globex-trap/live/latest.json` next to it as `opening-hour/zones.json`.
2. Replace `RUN_NOTE` (the `<p class="note" id="runnote">` tag, it appears once) with one or two fresh sentences:
   which armed zones have the trend with them and how far price is, the daily trend of NQ / ES, any new diary
   trades and results. Plain words.
3. Publish with the Artifact tool: `file_path` = the HTML, `files` = `{"zones.json": "<path>"}`. Update the same
   artifact every run (keep its URL; first publish needs `icon` "chart"). Report URL:
   https://claude.ai/artifact/9cz7hg3WWjFkUcqAJHZkoW (title "Opening Hour Zones")
4. Verify in the browser (claude-in-chrome): headline and strip filled, armed rows present (or the empty text),
   clicking two rows switches the chart (15-minute candles with limit / stop / target / zone lines), diary and
   paper account render. The page is a cross-origin iframe; errors show in the headline ("Data could not be loaded").

## Reply to the user

Short: armed zones with the trend (market, side, limit, stop, target, valid until, distance), the ones waiting for
the trend in one line, the daily trend of NQ / ES, new diary trades and closed results (R and money), the account
(balance, return, max drawdown), the data date, the report link and `live/diary.xlsx`. Remind that it is a paper
log of fixed rules and that NQ and ES signals are partly one bet.

## Gotchas

- Times are New York throughout; the daily trend uses the CME day (18:00 New York roll).
- A zone is armed only after the 8th candle after its base closes (pivot check); before that it shows as "pivot
  check pending". A touch before that, or on the base day, uses the zone up.
- lightweight-charts 4.1.3 from jsDelivr; price lines without `title`; `localization.locale = 'en-US'`; mouse-wheel
  zoom off (same choices as the seasonal page). Candle times are New York wall-clock sent as UTC.
