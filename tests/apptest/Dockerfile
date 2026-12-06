# Test-only image: runs the real USAMV ScreenShare app code (Electron, Linux build) on a virtual
# X display with a compositor (so the transparent panel really is transparent), driven via CDP.
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      xvfb xcompmgr x11-xserver-utils imagemagick unzip ca-certificates python3 python3-websocket python3-pil \
      libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libgtk-3-0 libgbm1 libasound2t64 libxkbcommon0 \
      libxcomposite1 libxdamage1 libxrandr2 libxfixes3 libpango-1.0-0 libcairo2 libx11-xcb1 libxshmfence1 \
      fonts-dejavu-core dbus-x11 \
  && rm -rf /var/lib/apt/lists/*
ENV DISPLAY=:9
