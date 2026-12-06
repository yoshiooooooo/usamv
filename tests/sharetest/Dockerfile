# Test-only image: a WebRTC/WHIP publisher that behaves like the laptop app (aiortc).
# Sends a synthetic 1080p "slide" with a wall-clock barcode (latency measurement) + a tone.
FROM python:3.13-slim
RUN pip install --no-cache-dir aiortc==1.14.0 aiohttp==3.12.15 numpy==2.3.4
COPY publisher.py /publisher.py
ENTRYPOINT ["python", "/publisher.py"]
