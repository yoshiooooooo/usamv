# Test-only: runs the Windows installer and Windows player under Wine + a virtual display.
FROM debian:trixie-slim
RUN dpkg --add-architecture i386 && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      wine wine64 wine32:i386 xvfb xauth ca-certificates procps x11-utils imagemagick \
 && rm -rf /var/lib/apt/lists/*
ENV WINEDEBUG=-all WINEPREFIX=/wine
RUN xvfb-run -a wineboot --init >/dev/null 2>&1; wineserver -w; true
