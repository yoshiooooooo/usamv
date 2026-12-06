#!/usr/bin/env bash
# Builds dist/USAMV-ScreenShare-Setup.exe (Electron app + launcher + NSIS installer) in containers.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/screenshare"; V=45.6.1; RC=2.0.0
mkdir -p "$S/vendor" "$ROOT/dist"
cd "$S/vendor"
# Electron (Windows x64), verified against the release's SHASUMS256.txt
[ -f SHASUMS256.txt ] || curl -sSLO "https://github.com/electron/electron/releases/download/v$V/SHASUMS256.txt"
Z="electron-v$V-win32-x64.zip"
[ -f "$Z" ] || curl -sSLO "https://github.com/electron/electron/releases/download/v$V/$Z"
grep " \*$Z\$" SHASUMS256.txt | sed 's/ \*/  /' | sha256sum -c - >/dev/null
# rcedit (sets the icon and version info of the app's exe); pinned hash
[ -f rcedit-x64.exe ] || curl -sSLo rcedit-x64.exe "https://github.com/electron/rcedit/releases/download/v$RC/rcedit-x64.exe"
sha256sum -c rcedit-x64.exe.sha256 >/dev/null

# launcher
docker run --rm -v "$S/launcher":/src -v usamv-gocache:/go -w /src golang:1.24-bookworm \
  bash -c 'GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags "-s -w -H windowsgui" -o build/USAMV-ScreenShare.exe .'

# assemble
W="$S/build/win/USAMV ScreenShare"
rm -rf "$S/build/win"; mkdir -p "$W/app"
python3 -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$S/vendor/$Z" "$W/app"
mv "$W/app/electron.exe" "$W/app/USAMV-ScreenShare-App.exe"
rm -f "$W/app/resources/default_app.asar"
find "$W/app/locales" -name '*.pak' ! -name 'en-US.pak' ! -name 'ro.pak' -delete
mkdir -p "$W/app/resources/app"
cp -r "$S/app/." "$W/app/resources/app/"
cp "$S/launcher/build/USAMV-ScreenShare.exe" "$W/"
VER=$(python3 -c "import json;print(json.load(open('$S/app/package.json'))['version'])")
docker run --rm -v "$S":/s usamv/winetest bash -c "cd '/s/build/win/USAMV ScreenShare/app' && \
  wine /s/vendor/rcedit-x64.exe USAMV-ScreenShare-App.exe --set-icon /s/usamv-share.ico \
    --set-version-string ProductName 'USAMV Partajeaza ecranul' --set-version-string FileDescription 'USAMV Partajeaza ecranul' \
    --set-version-string CompanyName USAMV --set-version-string OriginalFilename USAMV-ScreenShare-App.exe \
    --set-file-version $VER --set-product-version $VER 2>/dev/null; wineserver -w"

# installer
docker run --rm -v "$ROOT":/w -w /w/screenshare/installer debian:trixie-slim bash -c \
  'apt-get update -qq >/dev/null && apt-get install -y -qq nsis >/dev/null 2>&1 && makensis -V2 -WX usamv-screenshare.nsi'
ls -la "$ROOT/dist/USAMV-ScreenShare-Setup.exe"
(cd "$ROOT/dist" && sha256sum USAMV-ScreenShare-Setup.exe | tee USAMV-ScreenShare-Setup.exe.sha256)
