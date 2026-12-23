#!/usr/bin/env bash
# Saturday refresh of the COT Extremes Board on the tailnet pages (~/trading/pages/cot), after Friday's CFTC release:
# the cot-page-report skill's data steps, then cot_page.py writes the week's text by rule (no Claude session).
#   https://kaitsu-vm.tail01a6ac.ts.net:8444/cot/
#
# Runs from the systemd user timer trading-cot.timer (Sat 09:30 Europe/Helsinki). By hand:
#   ~/trading/scheduled/cot_weekly.sh
# Log: ~/trading/scheduled/logs/cot_<date>.log
set -u
export TZ=Europe/Helsinki
root="$(cd "$(dirname "$0")/.." && pwd)"
lab="$root/strategy-lab"
py="$root/.venv/bin/python"
out="$root/scheduled/out/cot"
logs="$root/scheduled/logs"
mkdir -p "$out" "$logs"
exec > >(tee -a "$logs/cot_$(date +%F_%H%M).log") 2>&1

step() {   # step <name> <command...>
    echo; echo "=== $1  $(date +%T)"; shift
    "$@" || echo "!!! exit code $?"
}

for i in $(seq 30); do curl -sf -o /dev/null https://github.com && break; sleep 10; done

# 1. Seasonality database: COT + prices (all 7 currency futures, the 21 cross price files), COT track records,
#    weekly outlook (cot_reads.json, cross_picks.json), seasonality of every board chip
cd "$root/Seasonality"
step 'fetch_data' "$py" fetch_data.py
step 'build_cot' "$py" build_cot.py
step 'make_weekly' "$py" make_weekly.py
step 'export_board_season' "$py" export_board_season.py

# 2. Board data: strategy-lab COT cache, FX dealer ranking, prices + COT index of every chip
cd "$lab"
step 'git pull (strategy-lab)' git pull --ff-only origin master
step 'cot_fetcher' "$py" data/cot_fetcher.py
step 'dealer_rank_live' "$py" strategies/cot_fx_rank/dealer_rank_live.py
cd "$lab/research/cot_price_link"
step 'chart_data' "$py" chart_data.py \
    --symbols eurusd,gbpusd,usdjpy,usdcad,audusd,nzdusd,usdchf,dxy,xauusd,xagusd,usoil,ndx,us2000,us500,us30,copper,natgas,heatoil,gasoline,wheat,corn,soybeans,soymeal,sugar,livecattle,feedercattle,leanhogs \
    --crosses eurgbp,euraud,eurnzd,eurcad,eurchf,eurjpy,gbpaud,gbpnzd,gbpcad,gbpchf,gbpjpy,audnzd,audcad,audchf,audjpy,nzdcad,nzdchf,nzdjpy,cadchf,cadjpy,chfjpy \
    --weeks 200 --out "$out/chart_data.json"

# 3. page: data next to it, text by rule, then the served copy
cp "$root/Seasonality/reports/season_board.json" "$lab/strategies/cot_fx_rank/live/dealer_rank.json" "$out/"
cd "$root"
step 'cot_page' "$py" scheduled/cot_page.py
mkdir -p "$HOME/trading/pages"
cp "$root/scheduled/pages_index.html" "$HOME/trading/pages/index.html"
step 'copy page' cp -r "$out" "$HOME/trading/pages/"
step 'push_live_state' bash "$root/scheduled/push_live_state.sh" "$lab"

echo; echo "=== done  $(date +%T)"
