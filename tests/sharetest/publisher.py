"""WHIP test publisher for USAMV screen sharing (stands in for the Windows app on Linux).

  python publisher.py --server URL --token TOKEN --devices pc01,pc02 --seconds 60 [--size 1920x1080]

Frames carry a 24-bit barcode of the wall clock (ms) so a receiver screenshot gives the
glass-to-glass delay. Exit code 0 = session went live and was stopped cleanly.
"""
import argparse
import asyncio
import fractions
import json
import sys
import time
import uuid

import aiohttp
import numpy as np
from aiortc import RTCPeerConnection, RTCSessionDescription, MediaStreamTrack, RTCRtpSender
from aiortc.mediastreams import AUDIO_PTIME
from av import AudioFrame, VideoFrame

BITS, BLK = 24, 56


def barcode(img, ms, y0=40, x0=40):
    v = int(ms) & ((1 << BITS) - 1)
    img[y0 - 30:y0 + BLK + 30, x0 - 30:x0 + BITS * BLK + 30] = 128
    for i in range(BITS):
        img[y0:y0 + BLK, x0 + i * BLK:x0 + (i + 1) * BLK] = 255 if (v >> (BITS - 1 - i)) & 1 else 0


class Slide(MediaStreamTrack):
    kind = "video"

    def __init__(self, w, h, fps, noise=False):
        super().__init__()
        self.noise = noise
        self.w, self.h, self.fps = w, h, fps
        self.n = 0
        self.t0 = None
        base = np.full((h, w), 235, np.uint8)
        for k in range(10):     # "text lines"
            base[200 + k * 70:230 + k * 70, 140:140 + (900 + (k * 97) % 600)] = 40
        self.base = base

    async def recv(self):
        if self.t0 is None:
            self.t0 = time.time()
        target = self.t0 + self.n / self.fps
        d = target - time.time()
        if d > 0:
            await asyncio.sleep(d)
        y = self.base.copy()
        x = (self.n * 12) % (self.w - 200)
        y[self.h - 220:self.h - 120, x:x + 160] = 30     # moving block (some motion)
        if self.noise:   # worst case for the encoder: changing noise -> maximum bitrate
            y[300:300 + self.h // 3, 200:200 + self.w // 3] = np.random.randint(0, 255, (self.h // 3, self.w // 3), np.uint8)
        barcode(y, time.time() * 1000)
        uv = np.full((self.h // 2, self.w // 2), 128, np.uint8)
        f = VideoFrame(self.w, self.h, "yuv420p")
        f.planes[0].update(y.tobytes()); f.planes[1].update(uv.tobytes()); f.planes[2].update(uv.tobytes())
        f.pts, f.time_base = self.n * 3000, fractions.Fraction(1, 90000)
        self.n += 1
        return f


class Tone(MediaStreamTrack):
    kind = "audio"

    def __init__(self):
        super().__init__()
        self.ts = 0
        self.t0 = None

    async def recv(self):
        if self.t0 is None:
            self.t0 = time.time()
        n = int(48000 * AUDIO_PTIME)
        d = self.t0 + self.ts / 48000 - time.time()
        if d > 0:
            await asyncio.sleep(d)
        t = (np.arange(n) + self.ts) / 48000
        s = (np.sin(2 * np.pi * 440 * t) * 6000).astype(np.int16)
        f = AudioFrame(format="s16", layout="stereo", samples=n)
        f.planes[0].update(np.repeat(s, 2).tobytes())
        f.sample_rate, f.pts, f.time_base = 48000, self.ts, fractions.Fraction(1, 48000)
        self.ts += n
        return f


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", required=True); ap.add_argument("--token", required=True)
    ap.add_argument("--devices", required=True); ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--size", default="1920x1080"); ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--leave", choices=["stop", "vanish"], default="stop")
    ap.add_argument("--noise", action="store_true")
    a = ap.parse_args()
    w, h = map(int, a.size.split("x"))
    H = {"Authorization": "Bearer " + a.token, "X-USAMV-App": "test-publisher"}
    async with aiohttp.ClientSession(headers=H) as http:
        async with http.post(a.server + "/api/share/sessions", json={
                "devices": a.devices.split(","), "client_req": str(uuid.uuid4()), "version": "test"}) as r:
            j = await r.json()
            print("create", r.status, json.dumps(j, ensure_ascii=False), flush=True)
            if r.status != 200:
                return 3
        sid = j["session"]
        pc = RTCPeerConnection()
        vt = pc.addTransceiver(Slide(w, h, a.fps, a.noise), direction="sendonly")
        vt.setCodecPreferences([c for c in RTCRtpSender.getCapabilities("video").codecs if c.mimeType == "video/H264"])
        pc.addTransceiver(Tone(), direction="sendonly")
        await pc.setLocalDescription(await pc.createOffer())
        async with http.post(a.server + j["whip"], data=pc.localDescription.sdp,
                             headers={"Content-Type": "application/sdp"}) as r:
            ans = await r.text()
            print("whip", r.status, flush=True)
            for line in ans.splitlines():
                if line.startswith("a=candidate"):
                    print("  server candidate:", line[12:], flush=True)
            if r.status != 201:
                print(ans); return 4
        await pc.setRemoteDescription(RTCSessionDescription(ans, "answer"))
        t0, live_at = time.time(), None
        while time.time() - t0 < a.seconds:
            async with http.post(f"{a.server}/api/share/sessions/{sid}/heartbeat", json={
                    "width": w, "height": h, "fps": a.fps, "encoder": "aiortc-libx264", "hw": False,
                    "target_kbps": 2000, "pc_state": pc.connectionState}) as r:
                hb = await r.json()
                if r.status != 200:
                    print("heartbeat", r.status, hb, flush=True); return 5
                if hb.get("status") == "live" and not live_at:
                    live_at = time.time(); print(f"live after {live_at - t0:.2f}s connected={hb.get('connected')}", flush=True)
            await asyncio.sleep(2)
        print("final heartbeat", hb, flush=True)
        if a.leave == "stop":
            async with http.delete(f"{a.server}/api/share/sessions/{sid}") as r:
                print("stop", r.status, flush=True)
        await pc.close()
        return 0 if live_at else 6

sys.exit(asyncio.run(main()))
