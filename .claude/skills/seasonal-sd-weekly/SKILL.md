---
name: seasonal-sd-weekly
description: Weekly run of the Seasonal S/D strategy agent - refresh prices and COT, scan the 30-market basket for fresh daily supply/demand zones inside agreeing seasonal windows (target at the opposing weekly zone, correlation sizing), update the trade diary, and publish the HTML setups report. Use when the user asks for this week's seasonal S/D setups, the seasonal setups report, the trade diary, or to run / refresh the strategy agent.
---

# Seasonal S/D weekly agent

Runs the strategy built and tested in `strategy-lab/strategies/weekly_sd_zones` (exp24-exp36, see its RESULTS.md):
fresh 2-candle-base daily zones, only in the direction of a walk-forward seasonal window of >= 8/10, target at the
nearest opposing weekly zone (cap 6R, skip below 1.5R of room), size 1 / (1 + open trades sharing a currency in the
same direction), 30 markets (NZDUSD, EURNZD, EURAUD, USDJPY, EURCAD left out). COT is quoted from the last weekly
outlook as context; the backtest did not use it, so it never changes the go / no-go or the size.

Three outputs, every run:
1. **Setups for the coming week** - `strategy-lab/strategies/weekly_sd_zones/live/latest.json`
2. **HTML report** - this skill's `template.html` + `latest.json` published as an Artifact (same family as the COT
   Extremes Board of the `cot-page-report` skill)
3. **Trade diary** - `live/diary.csv` and `live/diary.md`: every trade the rules produced since the diary start,
   with the reason for entry, stop, target, room, season, COT at entry, COT sequence v2 and size; status / exit
   updated each run. The same diary as a workbook, `live/diary.xlsx`: sheet **Trades** (one row per trade, risk and
   P/L in money), **Account** (ledger of every entry and exit with the running balance), **Summary**.
   **Paper account:** starts at 10,000; a full-size trade risks 1% of the balance at its fill, a correlation-sized
   one that share (e.g. 1/2 -> 0.5%); P/L = R x the amount risked, so the balance compounds on closed trades
   (`START_BALANCE` / `RISK_PCT` in `live_setups.py`). Open trades show P/L at the last close, not booked.
   **COT seq** (exp41 V2: commercials' latest 3-year extreme, then large specs back off their own extreme; holds until
   the opposite signal) is context only, like the COT outlook read - it helped the majors' trades in both halves of the
   backtest on small samples. Crosses show "no COT contract" there and get **cross comm** instead (exp42): the
   commercials' two-leg 3-year index - "comm against ⚠" when it sits at an extreme against the trade (≤ 20 for a buy,
   ≥ 80 for a sell; such cross trades lost in both halves of the backtest), else "comm agrees" / "comm neutral".
   A warning flag only: mention any "comm against" setup explicitly in the reply.
   **Last 4 years** (per setup): `season_hist` = the window's move from its first to its last day in each of the last
   four completed years (hit = moved its way; flatters the window, those years were partly in its 10-year pick
   history) and `trade_hist` = this strategy's own closed trades in that market and direction over four years
   (wins / trades, total R, open count). Quote both for the tradable setups.

**Dealers source (added 2026-10-26, exp55 / exp55b).** FX zones with NO seasonal window are also listed and traded when
the FX dealer ranking agrees: the dealers' 156-week COT index (CFTC TFF via `research/cot_fx_tff`) of the bought
currency at least 25 points above the sold one's (USD = 50; report usable from the Saturday after its Tuesday date).
Every diary trade has `source` = "season" / "season + dealers" (season trade the dealers also agree with) / "dealers",
plus `dealer_read`. Two paper accounts, each sized against its own open trades: **season** (season and season + dealers,
the original rule, unchanged) = `account`, and **dealers** (dealers only) = `account_dealers`; `diary.stats` /
`diary.stats_dealers`. Dealer trades before 2026-10-26 were added in a backfill (COT "not logged"). Tracked side by side
before any rule change: backtest season OR dealers 0.93 / 1.49 monthly Sharpe (2016-21 / 2022-26) vs 0.05 / 1.43 for
season alone; the zone beat random entries in the dealers' direction by ~0.27R. Run
`strategy-lab/strategies/cot_fx_rank/dealer_rank_live.py` first (it refreshes `data/cot_tff`). In the reply, list the
dealer setups separately and quote both accounts.

All rules live in the research code; `live_setups.py` imports it (exp24 / exp32 / exp33 / weekly_sd_zones). Never
re-implement a rule in the skill or the page - change the research code and its RESULTS.md instead.

## Run sequence (weekly, best after Friday's close and the Friday COT release)

From the repo root `C:\Users\kaipi\OneDrive\Tradingview-claude`:

```
cd Seasonality
python fetch_data.py                 # majors / metals / crude / indices daily OHLC + COT (CFTC) -> data/
python make_weekly.py                # weekly COT outlook -> reports/weekly_<date>.html, cross_picks.json, cot_reads.json
cd ../strategy-lab
python data/fetch_dukascopy.py EURGBP EURAUD EURNZD EURCAD EURCHF EURJPY GBPAUD GBPNZD GBPCAD GBPCHF GBPJPY AUDNZD AUDCAD AUDCHF AUDJPY NZDCAD NZDCHF NZDJPY CADCHF CADJPY CHFJPY
cd strategies/weekly_sd_zones
python live_setups.py                # setups + diary -> live/latest.json, live/diary.csv, live/diary.md
```

- Dukascopy throttles (HTTP 503): split the 21 crosses into 4-5 groups and run them as parallel processes. Finished
  months are cached; the running month comes from the per-day 1-minute files, so a weekly run only downloads the new
  days. Check every cross ends on the last finished UTC weekday before scanning (`live_setups.py` prints "data to").
- `make_weekly.py` is the COT outlook. If the user already generated this week's outlook, do not rerun it; the
  scanner reads `Seasonality/reports/cot_reads.json` (report date and COT week are inside and are shown on the page).
- The first run ever seeded the diary with `--since 2026-08-01`. Never pass `--since` again: entry-time fields
  (reason, COT, size) of logged trades must not be rewritten. Trades from a backfill carry COT "not logged".

## Build and publish the report

1. Copy `template.html` (this directory) to the scratchpad as `setups/index.html`; copy `live/latest.json` next to
   it as `setups/setups.json`.
2. Replace `WEEK_NOTE` with one or two fresh sentences from the data: which tradable setups are nearest, which
   currency theme dominates (several JPY crosses = one bet), any COT disagreement worth knowing, diary result.
   Plain words; no hype. Everything else on the page is rendered from `setups.json`.
3. Publish with the Artifact tool: `file_path` = the HTML, `files` = `{"setups.json": "<path>"}`. Update the same
   artifact every week (pass its `url`) so the link stays the same; first publish needs an `icon` ("chart").
   Report URL: https://claude.ai/artifact/C3kLk2zRMZnFdxrdMp7NwR (title "Seasonal S/D Setups")
4. Verify in the browser before calling it done (claude-in-chrome): headline and strip filled, the setup table has
   rows, clicking two or three rows switches the chart (candles + limit / stop / target lines), slots and diary
   render, both themes readable. The page runs in a cross-origin iframe: errors only show in the page itself
   (the headline turns into "Data could not be loaded" with the message).

## Reply to the user

Short: tradable setups (market, side, limit, stop, target R, distance in ATR, season, COT agree / against, COT seq,
size), skipped ones in one line, new diary trades since the last run and closed results (R and money), the account
(balance, return, max drawdown, open risk / P/L), the report link and the path of `live/diary.xlsx`. Remind that the
diary is a paper log of the rules, and that COT is context only.

## Gotchas

- lightweight-charts 4.1.3 from jsDelivr (CSP); price lines without `title` (labels would cover the candles);
  `localization.locale = 'en-US'`; mouse-wheel zoom off. Same choices as the COT board - see `cot-page-report`.
- Only the nearest zone per market and side is listed (the others are counted as "+n further"), and nothing
  further than 5 ATR from price; zones with no seasonal window of their direction are not setups even if fresh.
  Trades are detected over all fresh zones, not only the listed ones. The TradingView indicator (`Seasonality/pine/Seasonal_SD_Zones.pine`) shows the same rules
  on a chart; run `Seasonality/export_pine.py` each January for the new year's windows.
- `diary.csv` is the record. If a trade must be corrected by hand, edit only `status` / `exit_*` / `R` columns.
