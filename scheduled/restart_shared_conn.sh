#!/bin/bash
# One-off (2026-12-23): restart the 7 bots that now share one IB connection for orders + data.
# A bot with an open trade (by its orders clientId) is skipped and reported on Telegram.
cd /home/kaitsu/trading/setup || exit 1
LOG=/home/kaitsu/trading/logs/restart_shared_conn_2026-12-23.log
exec >>"$LOG" 2>&1
echo "[$(date '+%F %T')] start"
tg() {
  local token chat
  token=$(cat /home/kaitsu/.trading_alerts/telegram_token.txt 2>/dev/null || true)
  chat=$(cat /home/kaitsu/.trading_alerts/telegram_chat_id.txt 2>/dev/null || true)
  [ -n "$token" ] && [ -n "$chat" ] && curl -s -m 15 "https://api.telegram.org/bot${token}/sendMessage" \
      --data-urlencode "chat_id=${chat}" --data-urlencode "text=$1" >/dev/null || true
}
U=$(grep ^DB_USER= .env | cut -d= -f2-)
gw() { P=$(docker inspect -f '{{.State.Pid}}' ib-gateway-paper-2); sudo nsenter -t "$P" -n ss -tnH state established "( sport = :4004 )" | wc -l; }
before=$(gw); skipped=""; failed=""
for pair in open-absorb:56 rsi-reclaim:46 rsi2-dip:54 vwap-band-hold:64 vwap-or-bounce:58 vwap-or-engulf5:60 or-breakout-band:62; do
  s=${pair%%:*}; cid=${pair##*:}
  n=$(docker exec trading-postgres psql -U "$U" -d trading -Atc "select count(*) from trades where status='open' and metadata->>'ib_client_id'='$cid'")
  if [ "$n" != "0" ]; then echo "skip $s: $n open trade(s)"; skipped="$skipped $s"; continue; fi
  docker compose up -d --no-deps "$s" 2>&1 | grep -v PICKMY
  sleep 25
  c=$(sudo nsenter -t "$(docker inspect -f '{{.State.Pid}}' "$s")" -n ss -tnH state established "( dport = :4004 )" | wc -l)
  st=$(docker inspect -f '{{.State.Status}}' "$s")
  echo "$s: status=$st conns=$c"; docker logs --since 40s "$s" 2>&1 | grep -v -i "farm\|telegram ok" | tail -4
  [ "$st" = running ] && [ "$c" = 1 ] || failed="$failed $s(st=$st,conns=$c)"
done
after=$(gw)
echo "[$(date '+%F %T')] gateway connections $before -> $after; skipped:${skipped:- none}; failed:${failed:- none}"
if [ -n "$failed" ] || [ -n "$skipped" ]; then
  tg "⚠️ shared IB connection restart: gateway $before -> $after connections. Failed:${failed:- none}. Skipped (open trade):${skipped:- none}"
fi
