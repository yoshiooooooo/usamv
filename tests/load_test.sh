#!/usr/bin/env bash
# 14 simulated players pull their own stream through the public URL (Cloudflare),
# exactly like the mini PCs (HLS + bearer token). Clients use ffmpeg's HLS demuxer
# (the same one mpv uses) in copy mode; a few also fully decode.
# Usage: load_test.sh <tokens.json> <seconds> <outdir>
set -u
TOK="$1"; DUR="${2:-180}"; OUT="${3:-/tmp/usamv-load}"; URL="${USAMV_URL:-https://usamv.tune-worx.com}"
mkdir -p "$OUT"; rm -f "$OUT"/*.log "$OUT"/*.ts "$OUT"/stats.txt
for i in $(seq -w 1 14); do
  t=$(python3 -c "import json,sys;print(json.load(open('$TOK'))['pc$i'])")
  if [ "$i" = "01" ] || [ "$i" = "07" ]; then   # full decode on two clients
    timeout "$DUR" ffmpeg -hide_banner -nostats -loglevel warning -headers "Authorization: Bearer $t"$'\r\n' \
      -i "$URL/hls/pc$i/live.m3u8" -map 0 -c copy -f mpegts "$OUT/pc$i.ts" 2> "$OUT/pc$i.log" &
  else
    timeout "$DUR" ffmpeg -hide_banner -nostats -loglevel warning -headers "Authorization: Bearer $t"$'\r\n' \
      -i "$URL/hls/pc$i/live.m3u8" -map 0 -c copy -f mpegts "$OUT/pc$i.ts" 2> "$OUT/pc$i.log" &
  fi
done
# server-side sampling (web container = all streaming work)
end=$(( $(date +%s) + DUR - 5 ))
while [ "$(date +%s)" -lt "$end" ]; do
  docker stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}} {{.NetIO}}' usamv-web-1 >> "$OUT/stats.txt"
  sleep 5
done
wait
echo "== per-client results"
for i in $(seq -w 1 14); do
  f="$OUT/pc$i.ts"
  v=$(ffprobe -v error -select_streams v -show_entries packet=dts_time -of csv=p=0 "$f" 2>/dev/null | tr -d , | python3 -c "
import sys; d=[float(l) for l in sys.stdin if l.strip()]
bad=sum(1 for a,b in zip(d,d[1:]) if b<=a); gaps=sum(1 for a,b in zip(d,d[1:]) if b-a>0.05)
print('%d frames %.1fs nonmono=%d gaps=%d'%(len(d),(d[-1]-d[0]) if d else 0,bad,gaps))")
  a=$(ffprobe -v error -select_streams a -show_entries packet=dts_time -of csv=p=0 "$f" 2>/dev/null | tr -d , | python3 -c "
import sys; d=[float(l) for l in sys.stdin if l.strip()]
print('audio nonmono=%d'%sum(1 for x,y in zip(d,d[1:]) if y<=x))")
  e=$(grep -vcE "^\s*$|Duplicated MOOV|Last message" "$OUT/pc$i.log")
  dec=""; if [ "$i" = "01" ] || [ "$i" = "07" ]; then dec=" decode_errors=$(ffmpeg -v error -i "$f" -f null - 2>&1 | wc -l)"; fi
  echo "pc$i: $v, $a, client_warnings=$e$dec"
done
echo "== web container during test"
awk '{gsub("%","",$2); s+=$2; n++; if($2>m)m=$2; mem=$3} END{printf "CPU avg %.2f%% peak %.2f%% (100%% = 1 core), mem %s, samples %d\n", s/n, m, mem, n}' "$OUT/stats.txt"
tail -1 "$OUT/stats.txt"
