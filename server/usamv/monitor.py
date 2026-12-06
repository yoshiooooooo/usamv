"""Lightweight host/container metrics from /proc (no extra processes)."""
import os
import time
from collections import deque


def _cpu_times():
    with open("/proc/stat") as f:
        p = f.readline().split()[1:]
    v = list(map(int, p))
    idle = v[3] + (v[4] if len(v) > 4 else 0)
    return sum(v), idle


def _meminfo():
    m = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":")
            m[k] = int(v.split()[0]) * 1024
    return m


def _net():
    rx = tx = 0
    with open("/proc/net/dev") as f:
        for line in f.readlines()[2:]:
            name, data = line.split(":", 1)
            if name.strip() == "lo":
                continue
            d = data.split()
            rx += int(d[0])
            tx += int(d[8])
    return rx, tx


def _cg(name):
    try:
        with open(f"/sys/fs/cgroup/{name}") as f:
            return f.read()
    except OSError:
        return ""


class Monitor:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.hist = deque(maxlen=120)  # 10 min at 5 s
        self._prev = None
        self.ncpu = os.cpu_count() or 1

    def sample(self, served_bytes):
        now = time.time()
        tot, idle = _cpu_times()
        rx, tx = _net()
        cg_usage = 0
        for line in _cg("cpu.stat").splitlines():
            if line.startswith("usage_usec"):
                cg_usage = int(line.split()[1])
        cur = (now, tot, idle, rx, tx, served_bytes, cg_usage)
        s = None
        if self._prev:
            pt, ptot, pidle, prx, ptx, psb, pcg = self._prev
            dt = max(now - pt, 0.001)
            dtot = max(tot - ptot, 1)
            m = _meminfo()
            st = os.statvfs(self.data_dir)
            s = {
                "ts": now,
                "cpu": round(100.0 * (1 - (idle - pidle) / dtot), 1),
                "app_cpu": round((cg_usage - pcg) / 1e6 / dt * 100.0 / self.ncpu, 2),
                "mem_used": m["MemTotal"] - m.get("MemAvailable", m["MemFree"]),
                "mem_total": m["MemTotal"],
                "app_mem": int((_cg("memory.current") or "0").strip() or 0),
                "net_rx_mbps": round((rx - prx) * 8 / dt / 1e6, 2),
                "net_tx_mbps": round((tx - ptx) * 8 / dt / 1e6, 2),
                "hls_mbps": round((served_bytes - psb) * 8 / dt / 1e6, 2),
                "disk_used": (st.f_blocks - st.f_bfree) * st.f_frsize,
                "disk_total": st.f_blocks * st.f_frsize,
                "disk_free": st.f_bavail * st.f_frsize,
                "load": os.getloadavg(),
            }
            self.hist.append(s)
        self._prev = cur
        return s

    def gpu(self):
        nodes = [n for n in os.listdir("/dev/dri")] if os.path.isdir("/dev/dri") else []
        return {"available": False,
                "note": "Serverul nu are GPU cu codare video (mașină virtuală). Tot conținutul e pregătit "
                        "dinainte, deci la redare nu se codează nimic.", "nodes": nodes}
