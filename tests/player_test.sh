#!/usr/bin/env bash
# Player recovery scenarios with the real supervisor (Linux build) + mpv.
# A check passes only with a heartbeat sent AFTER the event whose playback
# position advanced between two heartbeats (i.e. really playing again).
# Usage: player_test.sh <e2e state dir> <device id>
set -u
E="$1"; DEV="${2:-pc14}"; URL=https://usamv.tune-worx.com
ST=$(mktemp -d); NAME=usamv-sim-$DEV
api() { curl -s -b "$E/cookies.txt" -H 'X-USAMV: 1' -H 'Content-Type: application/json' -X "$1" "$URL$2" ${3:+-d "$3"}; }
hb() { api GET /api/admin/overview | python3 -c "
import json,sys; d=json.load(sys.stdin)
for x in d['devices']:
  if x['id']=='$DEV': h=x['health'] or {}; print(h.get('ts',0), h.get('time_pos',-1), h.get('state'), h.get('restarts'), h.get('reconnects'), x['streaming'], (h.get('error') or '-').replace(' ','_'))"; }
recovered() { # $1 event time, $2 timeout s
  local since=$1 t0=$(date +%s) prev=""
  while [ $(( $(date +%s) - t0 )) -lt ${2:-60} ]; do
    read ts pos st rs rc strm er <<<"$(hb)"
    if python3 -c "import sys; sys.exit(0 if float('$ts')>$since else 1)"; then
      if [ "$st" = "playing" ] && [ -n "$prev" ] && [ "$prev" != "$ts" ] && python3 -c "import sys; sys.exit(0 if float('$pos')!=float('$ppos') else 1)"; then
        echo "  RECOVERED in $(( $(date +%s) - ${since%.*} ))s (state=$st restarts=$rs reconnects=$rc streaming=$strm last_error=$er)"; return 0; fi
      prev=$ts; ppos=$pos
    fi
    sleep 2
  done
  echo "  FAILED to recover within ${2:-60}s (last: $(hb))"; return 1; }
sock() { docker exec $NAME sh -c 'ls -t /tmp/usamv-mpv-*.sock | head -1'; }

echo "== 1. fresh install as $DEV: enrollment needs admin approval (window closed)"
api POST /api/admin/devices/$DEV/revoke '{}' >/dev/null
echo "{\"server\":\"$URL\",\"device_id\":\"$DEV\"}" > "$ST/config.json"
docker rm -f $NAME >/dev/null 2>&1
T=$(date +%s); docker run -d --name $NAME -v /opt/usamv/player/build/usamv-player-linux:/usr/local/bin/usamv-player:ro -v "$ST":/state usamv/playertest usamv-player >/dev/null
sleep 6
REQ=$(api GET /api/admin/overview | python3 -c "import json,sys; r=[x for x in json.load(sys.stdin)['requests'] if x['device_id']=='$DEV']; print(r[-1]['id'] if r else '')")
echo "  pending request ${REQ:-NONE} (shown in Administrare); approving"; api POST /api/admin/enroll/$REQ/approve '{}' >/dev/null
recovered $T 60

echo "== 2. mpv crash (kill -9)";               T=$(date +%s); docker exec $NAME pkill -9 -x mpv; recovered $T 60
echo "== 3. supervisor crash (kill -9 --run)";  T=$(date +%s); docker exec $NAME sh -c 'kill -9 $(pgrep -f "usamv-player --run")'; recovered $T 60
echo "== 4. server restart (web container)";    T=$(date +%s); docker compose -f /opt/usamv/docker-compose.yml restart web >/dev/null 2>&1; recovered $T 90
echo "== 5. network outage 40 s";               docker network disconnect bridge $NAME; sleep 40; T=$(date +%s); docker network connect bridge $NAME; recovered $T 90
echo "== 6. password change for panel users does not touch the stream"
T=$(date +%s); echo "temporary-pass-$(date +%s)xx" | usamv user passwd claude-test --password-stdin --keep-sessions >/dev/null; recovered $T 40
echo "== 7. intentional close (Close stream) must NOT restart"
docker exec $NAME sh -c "echo '{\"command\":[\"script-message\",\"usamv-close\"]}' | socat - UNIX-CONNECT:$(sock)" >/dev/null
sleep 8; echo "  container (watchdog = PID 1): $(docker inspect -f '{{.State.Status}} exit={{.State.ExitCode}}' $NAME)"
echo "== player log"; tail -30 "$ST/logs/player.log"; echo "== watchdog log"; cat "$ST/logs/watchdog.log" 2>/dev/null
docker rm -f $NAME >/dev/null 2>&1
