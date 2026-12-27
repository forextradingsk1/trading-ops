#!/usr/bin/env bash
# Back up the paper strategies' live state - strategy-lab/strategies/*/live/ and */live_stocks/ (diaries, state.json, latest.json ...) -
# to the `live-state` branch of strategy-lab on GitHub: one commit per run, only when something changed.
#
# Writes through a temporary git index, so the server's master checkout, its index and the morning
# `git pull --ff-only` are never touched (the live files stay "modified" on master, as before).
# Called at the end of morning_update.sh and cot_weekly.sh. By hand:
#   ~/trading/scheduled/push_live_state.sh [strategy-lab dir]
# Restore one file:  git fetch origin live-state && git show origin/live-state:strategies/<s>/live/<file>
set -euo pipefail
lab="${1:-$(cd "$(dirname "$0")/.." && pwd)/strategy-lab}"
branch=live-state
cd "$lab"

export GIT_INDEX_FILE="$(mktemp -u)"
trap 'rm -f "$GIT_INDEX_FILE"' EXIT

parent=""
if git fetch -q origin "$branch" 2>/dev/null; then parent="$(git rev-parse FETCH_HEAD)"; fi
if [ -n "$parent" ]; then git read-tree "$parent"; else git read-tree --empty; fi
git add -A -f -- ':(glob)strategies/*/live/**' ':(glob)strategies/*/live_stocks/**' \
    ':(exclude,glob)strategies/orderflow/live/orderflow.db*'   # -f: some live files are gitignored on master
git rm -r -q -f --cached --ignore-unmatch -- "strategies/orderflow/live/orderflow.db*"   # also drop it from the previous backup
# GitHub refuses files over 100 MB. The order-flow tick database (raw ticks, all kept since 2026-12-27, not strategy state) is
# excluded above since 2026-12-12; this also leaves out any other file over 50 MB.
git ls-files -s | while read -r mode sha stage path; do
    if [ "$(git cat-file -s "$sha")" -gt 50000000 ]; then
        echo "live-state: skipping big file $path"; git rm -q -f --cached -- "$path"
    fi
done
tree="$(git write-tree)"
if [ -n "$parent" ] && [ "$tree" = "$(git rev-parse "$parent^{tree}")" ]; then
    echo "live-state: no change since ${parent:0:8}"
    exit 0
fi
commit="$(git -c user.name=kaitsu-vm -c user.email=kaitsup@gmail.com commit-tree "$tree" ${parent:+-p "$parent"} \
    -m "live state $(date -u '+%F %H:%M') UTC (kaitsu-vm)")"
git push -q origin "$commit:refs/heads/$branch"
echo "live-state: pushed ${commit:0:8} ($(git ls-tree -r --name-only "$tree" | wc -l) files)"
