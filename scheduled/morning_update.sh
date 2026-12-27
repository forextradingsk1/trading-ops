#!/usr/bin/env bash
# Tue-Sat morning refresh (previous trading day's close) of the paper strategy pages - the server (kaitsu-vm) version of
# morning_update.ps1. Same Python steps in the same order; instead of the claude.ai publish, page_notes.py writes the
# run notes and the pages are copied to ~/trading/pages, which `tailscale serve` shows to the tailnet on port 8444:
#   https://kaitsu-vm.tail01a6ac.ts.net:8444/
#
# Runs from the systemd user timer trading-morning.timer (Tue-Sat 07:05 Europe/Helsinki). By hand:
#   ~/trading/scheduled/morning_update.sh
# Log: ~/trading/scheduled/logs/morning_<date>.log
set -u
export TZ=Europe/Helsinki          # the server clock is UTC; the scripts' dates and times are Finnish, as on the PC
root="$(cd "$(dirname "$0")/.." && pwd)"
lab="$root/strategy-lab"
py="$root/.venv/bin/python"
out="$root/scheduled/out"
logs="$root/scheduled/logs"
mkdir -p "$out" "$logs"
exec > >(tee -a "$logs/morning_$(date +%F_%H%M).log") 2>&1

step() {   # step <name> <command...>
    echo; echo "=== $1  $(date +%T)"; shift
    "$@" || echo "!!! exit code $?"
}

# 1. network
for i in $(seq 30); do curl -sf -o /dev/null https://github.com && break; sleep 10; done

# 2. Opening Hour zones
cd "$lab"
step 'git pull (strategy-lab)' git pull --ff-only origin master
step 'fetch_ib_1min' "$py" strategies/globex-trap/fetch_ib_1min.py      # NQ / ES / YM 1-min straight from the IB paper gateway
# OHZ backtest by grade for the page's last section (Saturdays; ~minutes) - read by live_opening_hour.py
[ "$(date +%u)" = 6 ] && step 'ohz_grade_backtest' "$py" strategies/globex-trap/ohz_grade_backtest.py
step 'live_opening_hour' "$py" strategies/globex-trap/live_opening_hour.py
# Alpha Ops 001 real account (OHZ A + B by hand on NAS100 / US500 CFDs, live/ops001/): state, next orders in CFD prices
step 'prop_ops001' "$py" strategies/globex-trap/prop_ops001.py
# Index reversal + breakout (ES / NQ / YM 1-minute, paper since the session of 2026-11-02): diary + page data
step 'live_intraday' "$py" strategies/topdown_intraday/live_intraday.py

# 3. Seasonal S/D: majors / metals / indices + COT, the 21 crosses (parallel groups, Dukascopy throttles), scan
cd "$root/Seasonality"
step 'fetch_data' "$py" fetch_data.py
cd "$lab"
groups=('EURGBP EURAUD EURNZD EURCAD EURCHF' 'EURJPY GBPAUD GBPNZD GBPCAD GBPCHF'
        'GBPJPY AUDNZD AUDCAD AUDCHF AUDJPY' 'NZDCAD NZDCHF NZDJPY CADCHF CADJPY CHFJPY')
for script in fetch_dukascopy fetch_dukascopy_h1; do
    echo; echo "=== $script (4 groups)  $(date +%T)"
    pids=()
    for g in "${groups[@]}"; do
        n="${g%% *}"
        # word splitting of $g is wanted: one argument per market
        timeout 1800 "$py" "data/$script.py" $g > "$logs/${script}_$n.out" 2> "$logs/${script}_$n.err" &
        pids+=($!)
    done
    # wait for these jobs only: a bare `wait` also waits for the `exec > >(tee ...)` logger, which never exits
    wait "${pids[@]}"
    for g in "${groups[@]}"; do n="${g%% *}"; tail -n 6 "$logs/${script}_$n.out"; done
done
step 'dealer_rank_live' "$py" strategies/cot_fx_rank/dealer_rank_live.py
cd "$lab/strategies/weekly_sd_zones"
step 'live_setups' "$py" live_setups.py
# Alpha Swing real account (A + B setups, entered by hand in live/alpha/): state, trail stops, next-trade sizing
step 'prop_account' "$py" prop_account.py
# Seasonal S/D stock books (Nasdaq 100 + Helsinki, long only, paper only - not on IB): own diary and page (stocks/)
cd "$root/Seasonality"
step 'fetch_stocks' "$py" fetch_stocks.py
cd "$lab/strategies/weekly_sd_zones"
[ -f live_stocks.py ] && step 'live_stocks' "$py" -W ignore live_stocks.py
# keeps today's scans (stocks, currencies) and the Nasdaq 100 member list in live_stocks/history/; warns when the disk runs low
step 'daily_saves' "$py" daily_saves.py
cd "$lab/strategies/base_breakout"
step 'vturn_live' "$py" vturn_live.py
step 'pullback_live' "$py" pullback_live.py
cd "$lab"
step 'live_gold' "$py" strategies/trend4h/live_gold.py
step 'live_zone_gap' "$py" strategies/gold_zone_gap/live_zone_gap.py      # second sheet of the gold page (paper)
# Level reaction rule + VWAP confluence fade (paper; frozen 2026-12-08): rebuilds ~/trading/pages/level-reaction, ~/trading/pages/vwap-fade
step 'level_rules' "$py" strategies/level_rules/live_rules.py

# Telegram morning summary
cd "$root"
step 'telegram_alerts' "$py" scheduled/telegram_alerts.py

# 4. pages: template + data next to it, run notes, then the served copy
skills="$root/.claude/skills"
mkdir -p "$out"/{opening-hour,setups,stocks,vturn,gold,intraday,prop}
cp "$skills/opening-hour-zones/template.html" "$out/opening-hour/index.html"
cp "$lab/strategies/globex-trap/live/latest.json" "$out/opening-hour/zones.json"
cp "$skills/seasonal-sd-weekly/template.html" "$out/setups/index.html"
cp "$lab/strategies/weekly_sd_zones/live/latest.json" "$out/setups/setups.json"
cp "$skills/seasonal-sd-weekly/stocks_template.html" "$out/stocks/index.html"
cp "$skills/seasonal-sd-weekly/prop_template.html" "$out/prop/index.html"
[ -f "$lab/strategies/weekly_sd_zones/live/alpha/latest.json" ] && cp "$lab/strategies/weekly_sd_zones/live/alpha/latest.json" "$out/prop/prop.json"
[ -f "$lab/strategies/globex-trap/live/ops001/latest.json" ] && cp "$lab/strategies/globex-trap/live/ops001/latest.json" "$out/prop/ops.json"
[ -f "$lab/strategies/weekly_sd_zones/live_stocks/latest.json" ] && cp "$lab/strategies/weekly_sd_zones/live_stocks/latest.json" "$out/stocks/stocks.json"
cp "$skills/vturn-setups/template.html" "$out/vturn/index.html"
cp "$lab/strategies/base_breakout/live/"{latest.json,note.json,pullback.json} "$out/vturn/"
mv "$out/vturn/latest.json" "$out/vturn/vturn.json"
cp "$skills/gold-fvg/template.html" "$out/gold/index.html"
cp "$lab/strategies/trend4h/live/latest.json" "$out/gold/gold.json"
cp "$lab/strategies/trend4h/live/note.json" "$out/gold/note.json"
[ -f "$lab/strategies/gold_zone_gap/live/latest.json" ] && cp "$lab/strategies/gold_zone_gap/live/latest.json" "$out/gold/zone.json"
cp "$lab/strategies/topdown_intraday/template.html" "$out/intraday/index.html"
cp "$lab/strategies/topdown_intraday/live/latest.json" "$out/intraday/intraday.json"
step 'page_notes' "$py" scheduled/page_notes.py
mkdir -p "$HOME/trading/pages"
cp "$root/scheduled/pages_index.html" "$HOME/trading/pages/index.html"
step 'copy pages' cp -r "$out"/{opening-hour,setups,stocks,vturn,gold,intraday,prop} "$HOME/trading/pages/"
# the COT board (cot_weekly.sh, Saturdays) gets the day's FX dealer ranking
[ -d "$HOME/trading/pages/cot" ] && cp "$lab/strategies/cot_fx_rank/live/dealer_rank.json" "$HOME/trading/pages/cot/"

# 5. back up the diaries / live state to the live-state branch of strategy-lab
step 'push_live_state' bash "$root/scheduled/push_live_state.sh" "$lab"

echo; echo "=== done  $(date +%T)"
