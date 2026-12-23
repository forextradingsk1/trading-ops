---
name: strategy-research
description: Run one iteration of the autonomous strategy-research loop in research/ — read the research state, propose new hypothesis-driven strategy specs, backtest them on the dev set, record insights, and report candidates. Use when the user asks to generate/research/discover new trading strategies, run the generator loop, or invokes /strategy-research (optionally with a number = specs to test this iteration, default 3). Pairs with /loop for repeated iterations and research/loop.ps1 for headless runs.
---

# Strategy research — one iteration

You are the strategy generator. The engine, gates and holdout lock are in
`research/` (read `research/CLAUDE.md` once if you haven't this session).
Your job: propose ideas that could be *real* edges, test them honestly, and
learn from failures. A run that finds nothing is a normal, successful run.

Arguments: `$ARGUMENTS` — first token = number of specs to test this iteration
(default 3 if empty; never more than 5). Anything after it is a **focus**
(e.g. `3 improve the NQ ORB fade, try RSI for entries`): when a focus is given,
spend every spec of this iteration on it, still following all rules below.

Python is always `C:\Python314\python.exe`; run commands from the repo root.

## 1. Read the state

```powershell
C:\Python314\python.exe research\run.py --context
```

This shows markets (data range, trials used / budget, families tried, best
Sharpe), candidates, holdout results, the last experiments with their failed
gates and hypotheses, and `research/journal/insights.md`.

## 2. Choose what to test

Pick each spec deliberately — write down (to yourself) the market, the family
and why, before writing JSON.

- **Spread effort.** Prefer markets with few trials and enough data for ≥100
  trades in the dev period. Don't spend more than 2 of this iteration's specs
  on one market. Rotate families (trend, breakout, mean_reversion, momentum,
  volatility) — check "Families tried".
- **Learn from failed gates**, don't just retune:
  - `trades` → the filter is too strict or the timeframe too slow.
  - `2x cost stress` → the edge per trade is too thin; use a higher timeframe
    or larger targets, not more trades.
  - `fold stability` → the edge is regime-dependent; either find the regime
    variable or drop the idea.
  - `max drawdown` with positive avg R → the stop or the trade frequency is wrong.
- **A tweak is a new trial.** Changing 50→60 on a failed idea burns budget and
  inflates false positives. Only revisit an idea with a *different mechanism*.
- **Simplicity:** ≤ 3 entry conditions per side, ≤ 4 indicators, round
  parameters (10/14/20/50/100/200), stop_atr 1–3, target_atr 1.5–6 or omitted.
  Session (intraday) specs may use ≤ 5 conditions per side and ≤ 5 indicators,
  because a pattern like an opening-range wick already takes 3.
- Symmetric long/short rules unless the hypothesis is directional (e.g. index
  long bias) — say so in the hypothesis.

## 3. Write specs

Write to `research/specs/gen/<name>.json`. Names: lowercase, unique, e.g.
`gbpusd_m15_rsi_fade_bbands`. Schema: `research/lab/spec.py`; examples:
`research/specs/*.json`. Always set `family`. The `hypothesis` must name the
market behaviour (who is forced to trade, what inefficiency) — not "RSI is
oversold".

Available operands: price fields `open high low close volume`, any declared
indicator, with lookback `name[1]`. Indicator types: sma, ema, rsi, atr,
highest, lowest, stdev (an indicator may use an earlier one as `source`), plus
`sub` / `div` for arithmetic: `{"type": "sub", "source": "orh", "other": "orl"}`
= OR width, `{"type": "div", "source": "or_width", "other": "datr"}` = OR width
in daily ATRs, `{"type": "sub", "source": "close", "other": "vwap"}` = VWAP distance.
Ops: `> < >= <= crosses_above crosses_below`. Conditions in a list are AND.

### Intraday markets (M1 / M5 / M15, session specs allowed)

- Futures NQ / ES / YM / RTY / MGC (micro gold) / CL (crude): times are **ET**.
  ES is the S&P 500 market (US500 CFD data is excluded). CL RTH ≈ 09:00–14:30 ET.
- Spot FX / gold `EURUSD_UTC` / `GBPUSD_UTC` / `USDJPY_UTC` (from 2023-12) and
  `XAUUSD_UTC` (from 2024-08): times are **London** time, so one session
  `00:00`–`22:00` holds Asia (00:00–08:00), London open (08:00) and New York
  (13:30–22:00). Use these, not the MT5 FX CSVs, for time-of-day ideas
  (London open, Asian range = OR with length 480 from 00:00, NY overlap).
  Short history means fewer trades — prefer M5/M15 setups that trade most days.

Add a `session` block (defaults shown, ET futures example):
`"session": {"start": "09:30", "end": "16:00", "entry_start": "09:45",
"entry_end": "15:30", "flatten": "15:55", "max_trades_per_day": 1}`.
Only session bars exist; positions are flattened at `flatten`; nothing carries
overnight — unless `"overnight": true`: then there is no flatten, positions
carry across sessions until stop/target/exit rule/`max_bars`, and stops are only
checked on session bars (an overnight gap fills at the next open). Multi-day
holds trade rarely, so they usually can't reach 100 dev trades — check such
ideas on longer daily history too. Extra indicator types (session specs only):

| type | meaning | `length` |
|---|---|---|
| `or_high` / `or_low` | opening-range high/low; NaN until the range has closed | minutes (e.g. 15, 30) |
| `vwap` | session VWAP | ignored |
| `session_open` | first open of the session | ignored |
| `prev_high` / `prev_low` / `prev_close` | previous session's levels | ignored |
| `minute` | minutes since session start (time-of-day rules) | ignored |
| `daily_adx` / `daily_atr` | previous session's daily ADX / ATR | days (14) |
| `weekday` | 0 = Monday … 4 = Friday | ignored |
| `day_of_month` | calendar day 1–31 | ignored |
| `tday_of_month` | nth trading session of the month (1 = first) | ignored |
| `bdays_to_month_end` | Mon–Fri days left in the month after today (0 = last business day) | ignored |
| `nyse_tday` | NYSE trading day of the month (1 = first); **prefer over `tday_of_month`** (which counts CME holiday short sessions) | ignored |
| `nyse_tdays_left` | NYSE trading days left in the month after today (0 = last trading day) | ignored |
| `days_to_fomc` | NYSE trading days until the next scheduled FOMC statement day (0 = FOMC day, statement 14:00 ET) | ignored |
| `days_to_opex` | NYSE trading days until monthly options expiry (third Friday; 0 = expiry day) | ignored |
| `pre_holiday` | 1 on the NYSE day before an NYSE holiday, else 0 | ignored |

The `nyse_*`, `days_to_*` and `pre_holiday` inputs are NaN on NYSE holidays
(CME short sessions with no cash market), so rules using them never fire there.
Data caveat: the futures data has **no RTH bars on quarterly expiry Fridays**
(third Friday of Mar/Jun/Sep/Dec) or 2026-05-22 → 06-19 — those days can't be traded.

**Globex / overnight sessions.** A session with `start >= end` wraps past
midnight. CME futures data (NQ/ES/YM/RTY/MGC/CL) has the full Globex session
18:00 → 17:00 ET, e.g. `"session": {"start": "18:00", "end": "17:00",
"entry_start": "02:00", "entry_end": "06:00", "flatten": "09:25", ...}` trades
the London session and is flat before the RTH open. All times are read in
session order; bars belong to the trading day the session ENDS on (Sunday
18:00 → Monday), so `weekday`, `prev_*`, `daily_atr`, `or_high` (from 18:00),
`vwap`, `session_open`, `sess_max/min` and the calendar inputs are per Globex
session. `minute` = minutes since 18:00. To use Asia/London ranges as levels for
the RTH session, use a Globex session and the RTH times inside it (e.g. entries
09:30-11:00, `sess_max(high)` up to then = overnight high), or `or_high` with
length 930 (= 18:00 → 09:30 range). Overnight liquidity is thinner: the 2×-cost
gate matters more there. Idea backlog: `research/journal/globex_backlog.md`.

Second series (two-market rules):

| type | meaning | fields |
|---|---|---|
| `aux_close` | close of the latest COMPLETED bar of an auxiliary series, today's bars only (NaN before the first one of the day) | `source`: `VIX`, `VXN` (Nasdaq-100 vol, use with NQ), `VIX9D`, `VIX3M` — Yahoo 1h, from 2023-12-26 |
| `sess_max` / `sess_min` | running session max/min (incl. the current bar) of any series | `source`: a price field or earlier indicator (`high[1]` lookbacks work as usual) |

Aux history starts late → set `"data_start": "2023-11-01"` on the spec so the
dev folds cover only the period with data (the holdout cutoff is unchanged).
Hourly aux values change only once an hour (`vol[4]` on M15 = previous hourly close).

OR groups: `entry_long_any` / `entry_short_any` (lists of conditions). If
non-empty, at least one of them must be true IN ADDITION to all of
`entry_long`/`entry_short`, e.g. "last trading day OR days 1–3":
`"entry_long_any": [{"left": "td", "op": "<=", "right": 3}, {"left": "left", "op": "<=", "right": 0}]`.

Exit options: `"stop_basis": "atr" | "daily_atr" | "points"` (`stop_atr` is
the multiplier of that basis; with `points` it is the distance in points) and
`"target_rr": 2.0` (target = RR x stop) instead of `target_atr`.

Rules are evaluated on the bar CLOSE and fill at the NEXT bar's open, so a
"confirmation" must be written explicitly with lookbacks, e.g. a fade of an
upper OR wick confirmed by the next bar:
`high[1] > orh`, `close[1] <= orh`, `close < orh`. Reference spec (the causal
ORB fade baseline): `research/specs/nq_m1_orb_fade_causal_baseline.json`.
Pine export is not available for session specs yet.

## 4. Run

```powershell
C:\Python314\python.exe research\run.py research\specs\gen\<name>.json
```

- Exit 2 / `REFUSED` (duplicate rules, name clash, budget) → it did not count;
  write a different spec instead.
- Validation error → fix the JSON and rerun (not a new trial).

## Current-regime rule (user policy — overrides older results)

Prefer what works **now**. The latest dev fold (the 4th, ending at the
holdout date) decides:
- A spec that made money in older folds but loses in the latest fold is not a
  candidate, however good its totals look (the `recent regime` gate fails it).
  Don't spend trials rescuing ideas whose edge has faded.
- A spec that failed overall but is strong in the latest fold prints
  `RECENT LEAD` — always report these to the user as potential strategies
  (latest-fold trades, avg R, PF), and prefer building on them over ideas
  that only worked in the past. Rank ideas by latest-fold performance first,
  totals second.
- Recent-only edges have fewer trades behind them; say so, and cross-check
  them on a related market like any other idea.

## 5. If a spec PASSES dev

1. Robustness check: write the *same rules* for one related market (e.g.
   EURUSD→GBPUSD, XAUUSD→XAGUSD, US500→US30) as a new spec with
   `_xcheck` in the name and run it. It needs positive avg R and PF ≥ 1.1 — not
   necessarily all gates.
2. Export Pine: `C:\Python314\python.exe research\run.py <spec> --pine`.
3. **Stop there.** Do NOT run `--holdout` and never use `--force` — spending
   the holdout is the user's decision. Report it as a candidate.

## 6. Record insights

Append at most 2 bullets to `research/journal/insights.md` (create it with a
`# Research insights` heading if missing) — durable, cross-experiment lessons
only, dated, e.g. `- 2026-10-10 XAUUSD H1: 50-bar breakouts have avg R ≈ 0
before costs; costs then make them negative. Breakout family on gold H1 looks
dead without a volatility filter.` Skip if nothing new was learned.

## 7. Report

End with a short summary:

| Spec | Market | Family | Trades | PF | Sharpe | AvgR | Verdict |

then candidates (or "none"), recent leads (or "none"), and one line on what the next iteration should
explore. Start the message with `CANDIDATE FOUND:` only if a spec passed dev
AND its `_xcheck` passed (the headless runner stops on that phrase). A dev pass
whose cross-check failed is not a candidate: say `DEV PASS, XCHECK FAILED:`
instead and keep researching.

## Never

- Edit anything under `research/lab/`, `research/run.py`,
  `research/holdout_cutoffs.json`, or `research/journal/experiments.jsonl`.
- Load or inspect bars after a market's holdout date in ad-hoc scripts.
- Run `--holdout`, `--force`, or `--rerun`.
- Delete or rewrite earlier specs to hide failures.
