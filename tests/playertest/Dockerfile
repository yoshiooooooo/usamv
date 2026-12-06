# Test-only image: runs the real USAMV supervisor + mpv like a mini PC.
# Default: null outputs. For latency tests mpv screenshots are decoded with python3-pil.
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends mpv ca-certificates socat procps python3-pil && rm -rf /var/lib/apt/lists/*
ENV USAMV_MPV=mpv USAMV_MPV_EXTRA="--vo=null --ao=null --hwdec=no" USAMV_HOME=/state
