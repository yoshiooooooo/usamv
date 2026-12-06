#!/usr/bin/env bash
# Live schedule test: pc06 normally plays its play-now playlist; a schedule with another
# playlist runs for one minute; checks the stream before, during and after.
set -u
E="$1"; U=https://usamv.tune-worx.com
T=$(python3 -c "import json;print(json.load(open('$E/tokens.json'))['pc06'])")
pl() { h=$(curl -s -H "Authorization: Bearer $T" $U/hls/pc06/live.m3u8 | grep m4s | tail -1 | cut -d/ -f5)
       docker compose -f /opt/usamv/docker-compose.yml exec -T web python -c "import sys;sys.path.insert(0,'/app');from usamv import db;r=db.connect().execute(\"select playlist_id from playlist_versions where render_hash='$h' order by id desc\").fetchone();print(r[0] if r else '$h')"; }
PID=$(cat $E/pl_02)   # a different playlist than pc06's own
read START END DAY TODAY <<<$(python3 -c "
from datetime import datetime,timedelta; from zoneinfo import ZoneInfo
n=datetime.now(ZoneInfo('Europe/Bucharest')); s=(n+timedelta(minutes=2)).replace(second=0,microsecond=0); e=s+timedelta(minutes=1)
print(s.strftime('%H:%M'), e.strftime('%H:%M'), s.isoweekday(), s.date().isoformat())")
echo "schedule $PID on pc06 $TODAY $START-$END (Bucharest), day $DAY"
curl -s -b $E/cookies.txt -H 'X-USAMV: 1' -H 'Content-Type: application/json' -X POST $U/api/play \
  -d "{\"pid\":\"$PID\",\"tvs\":[\"pc06\"],\"mode\":\"schedule\",\"from\":\"$TODAY\",\"to\":\"$TODAY\",\"days\":[$DAY],\"start\":\"$START\",\"end\":\"$END\",\"confirm\":true}"; echo
echo "before:  $(date +%T) $(pl)"
python3 -c "
import time; from datetime import datetime; from zoneinfo import ZoneInfo
n=datetime.now(ZoneInfo('Europe/Bucharest')); t=n.replace(hour=int('$START'[:2]),minute=int('$START'[3:]),second=0)
time.sleep(max(0,(t-n).total_seconds())+5)"
echo "during:  $(date +%T) $(pl)"; sleep 62
echo "after:   $(date +%T) $(pl)"
