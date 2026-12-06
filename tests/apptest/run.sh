#!/bin/bash
# inside usamv/apptest: virtual display + compositor + test clock + the app
rm -f /tmp/.X9-lock /tmp/.X11-unix/X9
Xvfb :9 -screen 0 1920x1080x24 -nolisten tcp >/dev/null 2>&1 &
sleep 1; xcompmgr >/dev/null 2>&1 &
/electron/electron --no-sandbox /t/clock >/dev/null 2>&1 &
sleep 2
exec /electron/electron --no-sandbox --remote-debugging-port=9222 --remote-allow-origins=* /app
