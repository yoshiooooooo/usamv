#!/usr/bin/env bash
# Builds the official Khronos Vulkan loader (vulkan-1.dll) for Windows x64 with MinGW.
# mpv.exe imports vulkan-1.dll statically; old GPU drivers ship an outdated copy that
# lacks some functions, and Windows then refuses to start mpv (0xC0000139). A current
# loader next to mpv.exe is used instead (Apache-2.0, see vendor/vulkan/LICENSE-vulkan-loader.txt).
set -euo pipefail
OUT="$(cd "$(dirname "$0")" && pwd)/vendor/vulkan"; TAG="${1:-vulkan-sdk-1.4.357.0}"
mkdir -p "$OUT"
docker run --rm -v "$OUT":/out -e T="$TAG" debian:trixie-slim bash -ec '
apt-get update -qq >/dev/null; apt-get install -y -qq git cmake ninja-build g++ gcc-mingw-w64-x86-64-posix g++-mingw-w64-x86-64-posix binutils-mingw-w64-x86-64 python3 ca-certificates >/dev/null 2>&1
cd /tmp
git -c advice.detachedHead=false clone -q --depth 1 -b $T https://github.com/KhronosGroup/Vulkan-Headers.git
git -c advice.detachedHead=false clone -q --depth 1 -b $T https://github.com/KhronosGroup/Vulkan-Loader.git
cmake -S Vulkan-Headers -B hb -G Ninja -DCMAKE_INSTALL_PREFIX=/tmp/vh >/dev/null && cmake --install hb >/dev/null
printf "set(CMAKE_SYSTEM_NAME Windows)\nset(CMAKE_SYSTEM_PROCESSOR x86_64)\nset(CMAKE_C_COMPILER x86_64-w64-mingw32-gcc-posix)\nset(CMAKE_CXX_COMPILER x86_64-w64-mingw32-g++-posix)\nset(CMAKE_RC_COMPILER x86_64-w64-mingw32-windres)\nset(CMAKE_FIND_ROOT_PATH /usr/x86_64-w64-mingw32 /tmp/vh)\nset(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)\nset(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)\nset(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE BOTH)\nset(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE BOTH)\n" > tc.cmake
cmake -S Vulkan-Loader -B lb -G Ninja -DCMAKE_TOOLCHAIN_FILE=/tmp/tc.cmake -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH=/tmp/vh -DBUILD_TESTS=OFF -DCMAKE_SHARED_LINKER_FLAGS="-static-libgcc -static" >/dev/null
cmake --build lb >/dev/null
x86_64-w64-mingw32-strip -o /out/vulkan-1.dll lb/loader/vulkan-1.dll
cp Vulkan-Loader/LICENSE.txt /out/LICENSE-vulkan-loader.txt; echo $T > /out/VERSION'
ls -la "$OUT"
