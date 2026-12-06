#!/usr/bin/env bash
# Removes everything created by the test suite so the system starts clean:
# test playlists + their schedules, test media, simulated device registrations,
# renamed devices (back to "PC 1".."PC 14"), enrollment requests, event log, test account.
# Usage: cleanup_test_data.sh <e2e state dir> <test account name>
set -euo pipefail
E="$1"; ACCOUNT="$2"; U=https://usamv.tune-worx.com
api() { curl -sf -b "$E/cookies.txt" -H 'X-USAMV: 1' -H 'Content-Type: application/json' -X "$1" "$U$2" ${3:+-d "$3"}; }
api POST /api/test/stop '{}' >/dev/null
api POST /api/admin/enroll/window '{"minutes":0}' >/dev/null
STATE=$(api GET /api/state)
for p in $(echo "$STATE" | python3 -c "import json,sys;print(' '.join(p['id'] for p in json.load(sys.stdin)['playlists']))"); do
  api DELETE /api/playlists/$p >/dev/null && echo "playlist $p deleted"; done
for m in $(echo "$STATE" | python3 -c "import json,sys;print(' '.join(m['id'] for m in json.load(sys.stdin)['media']))"); do
  api DELETE /api/media/$m >/dev/null && echo "media $m deleted"; done
for i in $(seq -w 1 14); do api POST /api/admin/devices/pc$i/revoke '{}' >/dev/null; done; echo "14 simulated device registrations revoked"
api POST /api/devices/names "{\"names\":{$(for i in $(seq 1 14); do printf '"pc%02d":"PC %d"%s' $i $i $([ $i -lt 14 ] && echo ,); done)}}" >/dev/null
for i in $(seq -w 1 14); do api POST /api/admin/devices/pc$i "{\"name\":\"PC $((10#$i))\",\"loc\":\"\"}" >/dev/null; done; echo "device names reset to PC 1..PC 14"
docker compose -f /opt/usamv/docker-compose.yml exec -T web python -c "
import sys;sys.path.insert(0,'/app');from usamv import db;c=db.connect()
c.execute('DELETE FROM enroll_requests'); c.execute('DELETE FROM events'); c.execute('DELETE FROM login_attempts')
c.execute(\"UPDATE devices SET last_seen=NULL,last_ip=NULL,health=NULL,player_version=NULL,hostname=NULL,machine_id=NULL\")
c.execute(\"DELETE FROM jobs WHERE status IN ('done','failed')\")
print('enrollment requests, event log, job history cleared')"
usamv user remove "$ACCOUNT"
