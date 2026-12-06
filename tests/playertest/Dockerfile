# Test-only image: runs the real USAMV supervisor + mpv (null outputs) like a mini PC.
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends mpv ca-certificates socat procps && rm -rf /var/lib/apt/lists/*
ENV USAMV_MPV=mpv USAMV_MPV_EXTRA="--vo=null --ao=null --hwdec=no" USAMV_HOME=/state
