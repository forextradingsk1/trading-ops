# Server scheduling (kaitsu-vm, user kaitsu)

Since 2026-10-30 the morning update and the price watcher run on the server, not on the Windows PC
(its "Claude morning update" / "Claude price watcher" tasks are disabled).

Layout: `~/trading` mirrors this repo's folders the pipeline uses (`strategy-lab/`, `Seasonality/`, `data/`,
`scheduled/`, `.claude/skills/*/template.html`), Python in `~/trading/.venv`, Telegram config in `~/.trading_alerts`.
The server copy is the live one: diaries and price data are updated there.

Units (systemd user units, `~/.config/systemd/user/`, lingering on so they run without a login):

- `trading-morning.timer`: Tue-Sat 07:05 Europe/Helsinki -> `scheduled/morning_update.sh`
- `trading-watcher.timer`: every 15 minutes -> `scheduled/price_watcher.py`
- `trading-cot.timer`: Sat 09:30 Europe/Helsinki -> `scheduled/cot_weekly.sh` (COT Extremes Board, `~/trading/pages/cot`;
  the text is written by rule in `scheduled/cot_page.py`)
- `trading-offsite-secrets.timer`: daily 01:45 UTC -> `scheduled/offsite_secrets.sh` (age-encrypted secrets, bot state
  volumes and watcher state to GitHub `trading-backups/salattu/`; the private key is NOT on the server)

Pages: `~/trading/pages`, served to the tailnet only by `tailscale serve --https=8444` ->
https://kaitsu-vm.tail01a6ac.ts.net:8444/ - and by IP, `trading-pages.service` (python http.server bound to
the Tailscale IP only, not reachable from the internet) -> http://100.127.25.13:8445/

    systemctl --user list-timers 'trading-*'
    systemctl --user start trading-morning.service        # a run now
    journalctl --user -u trading-watcher -n 20
    tail ~/trading/scheduled/logs/morning_*.log

## IB Gateway watchdog (since 2026-11-04)
`trading-ib-watchdog.service` runs `scheduled/ib_watchdog.py` (clientId 97, read-only): every 5 min it probes
`ib-gateway-paper` (127.0.0.1:4002) and `ib-gateway-paper-2` (:4005) with a 30-min EURUSD history request and listens
for 1100 / 1102. Down 10 min -> `docker restart` + Telegram (at most one per 30 min, 4 per day per gateway). A
competing live session (10197, or 162 "connected from a different IP address") is reported, never restarted. The live
gateway is not watched. One-off check: `~/trading/.venv/bin/python ~/trading/scheduled/ib_watchdog.py --check`.
Log: `journalctl --user -u trading-ib-watchdog`.

## Intraday engine, dry run (since 2026-11-16)
`trading-intraday-engine.service` runs `strategy-lab/strategies/topdown_intraday/engine.py` (IB clientId 178, read-only):
every minute it pulls the newest ES / NQ / YM 1-minute bars, runs the reversal and breakout rules of `live_intraday.py`
on the last 120 days and logs the orders it WOULD send (entry with stop / target in MES / MNQ / MYM, exits, the 16:59
New York flatten) to `strategies/topdown_intraday/live/engine_orders.jsonl`. No order is sent anywhere. Data comes from
`ib-gateway-paper-2` (port 4005, `IB_DATA_PORT` in the unit file), which has real-time CME / CBOT data - the bar is in
about 10 s after its close. `ib-gateway-paper` (4002) has only delayed data (~11 min). Every entry logs its `lag_min`.
Telegram (since 2026-11-16): the would-send events marked [DRY RUN] and heads-ups from `heads_up.py` before a trade
(breakout side within 0.15u of the old extreme or poked, 09:00-16:00; reversal forming / armed in a 4h zone), once per
setup and stage, logged to `live/engine_alerts.jsonl`; `ENGINE_TELEGRAM=0` in the unit file turns it off.
`engine.py --hu-test "2026-10-22 11:08"` prints the heads-ups at past minutes. Offline parity test:
`~/trading/.venv/bin/python strategies/topdown_intraday/engine.py --check 40`. Log: `journalctl --user -u trading-intraday-engine`.

`trading-orderflow.service` (since 2026-11-26) runs `strategy-lab/strategies/orderflow/recorder.py` (IB clientId 179,
read-only, port 4005): NQ front month tick-by-tick trades + quotes (aggressor side by the quote rule) and market depth
(20 rows; needs the CME depth subscription - without it IB error 354, the page shows "depth not subscribed" and the
recorder retries hourly). Writes `~/trading/pages/orderflow/` (index.html from `orderflow/template.html` at start, live.json every
30 s, tail.json every 2 s, archive/NQ_<date>.json at 17:00 New York). SQLite store `orderflow/live/orderflow.db`
(trades 60 days, depth 20 days). Gaps after a restart: IB 1-minute bars at once, historical ticks backfilled in the
background (tick rule). Page changes reach the server with git pull + `systemctl --user restart trading-orderflow`.
    journalctl --user -u trading-orderflow -n 30

## BTC RSI(2) dip paper tracker (since 2026-11-24)
`trading-crypto-rsi2.timer` (hourly at :07, 24/7) runs `strategy-lab/strategies/crypto_positioning/live_rsi2.py`: Binance
spot BTCUSDT daily klines (UTC days) -> daily close > SMA200 and RSI(2) < 10 = buy the close, exit at the first close
> SMA5, no stop (research/mean_reversion/rsi2_crypto5y.py). Diary from 2026-11-24, backfill from 2021-11-24; state in
`crypto_positioning/live/` (klines_BTC_1d.parquet, rsi2_diary.csv, rsi2_latest.json, rsi2_alerts_sent.json). Telegram:
watch (today's price at / below the entry trigger and above the SMA200 level), taken, closed. Page `~/trading/pages/crypto-rsi2/`.
Paper only, no orders.
    journalctl --user -u trading-crypto-rsi2 -n 20
    ~/trading/.venv/bin/python ~/trading/strategy-lab/strategies/crypto_positioning/live_rsi2.py --dry-run   # or --check

## Crypto continuation paper tracker (since 2026-11-21)
`trading-crypto-cont.timer` (every 15 min at :03/:18/:33/:48, 24/7 - crypto has no weekend, so it is not part of the
price watcher) runs `strategy-lab/strategies/crypto_positioning/live_cont.py`: Binance USD-M BTC / ETH 1h klines
(fapi, public, taker buy volume) -> the continuation rule (impulse, 24 h range, daily SMA50 + taker CVD filter, stop
entry beyond the range, 3R). Diary from 2026-11-21, rebuilt every run; state in `crypto_positioning/live/` (klines cache,
diary.csv, latest.json, alerts_sent.json; backed up to live-state). Telegram: primed / near (0.25R) / taken / closed,
each once. Page `~/trading/pages/crypto-cont/` (written by the script itself). Paper only, no orders.
    journalctl --user -u trading-crypto-cont -n 20
    ~/trading/.venv/bin/python ~/trading/strategy-lab/strategies/crypto_positioning/live_cont.py --dry-run
