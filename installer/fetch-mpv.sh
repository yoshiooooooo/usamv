#!/usr/bin/env bash
# Downloads and unpacks the exact mpv Windows build bundled in the installer
# (kept out of git: mpv.exe is 122 MB). Verifies the sha256 first.
set -euo pipefail
cd "$(dirname "$0")/vendor"
URL=https://github.com/shinchiro/mpv-winbuild-cmake/releases/download/20261105/mpv-x86_64-20261105-git-3138fc8eea.7z
[ -f mpv.7z ] || curl -fL -o mpv.7z "$URL"
sha256sum -c mpv.7z.sha256
docker run --rm -v "$PWD":/w -w /w debian:trixie-slim bash -c \
  'apt-get update -qq >/dev/null && apt-get install -y -qq p7zip-full >/dev/null 2>&1 && rm -rf mpv && mkdir mpv && 7z x -y -ompv mpv.7z >/dev/null'
echo "mpv ready in installer/vendor/mpv"
