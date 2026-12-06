#!/usr/bin/env bash
# Builds dist/USAMV-Player-Setup.exe (player + bundled mpv + installer) in containers.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
docker run --rm -v "$ROOT/player":/src -v usamv-gocache:/go -w /src golang:1.24-bookworm bash -c \
  'GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags "-s -w -H windowsgui" -o build/usamv-player.exe . &&
   CGO_ENABLED=0 go build -trimpath -ldflags "-s -w" -o build/usamv-player-linux .'
if [ ! -f "$ROOT/installer/vendor/mpv/mpv.exe" ]; then
  "$ROOT/installer/fetch-mpv.sh"
fi
mkdir -p "$ROOT/dist"
docker run --rm -v "$ROOT":/w -w /w/installer debian:trixie-slim bash -c \
  'apt-get update -qq >/dev/null && apt-get install -y -qq nsis >/dev/null 2>&1 && makensis -V2 -WX usamv-player.nsi'
ls -la "$ROOT/dist/USAMV-Player-Setup.exe"
sha256sum "$ROOT/dist/USAMV-Player-Setup.exe" | tee "$ROOT/dist/USAMV-Player-Setup.exe.sha256"
