"""Live system information via psutil."""

from __future__ import annotations

import os
import platform
import socket
import time
from typing import Any

import psutil


class SystemMonitor:
    def __init__(self) -> None:
        psutil.cpu_percent(None)  # prime the counter so the first reading is meaningful
        self._last_net = psutil.net_io_counters()
        self._last_net_t = time.time()

    def snapshot(self) -> dict[str, Any]:
        vm = psutil.virtual_memory()
        disk_path = os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/"
        try:
            du = psutil.disk_usage(disk_path)
            disk = {"percent": du.percent, "used_gb": du.used / 2**30, "total_gb": du.total / 2**30, "path": disk_path}
        except OSError:
            disk = {"percent": 0.0, "used_gb": 0.0, "total_gb": 0.0, "path": disk_path}
        battery = None
        try:
            b = psutil.sensors_battery()
            if b is not None:
                battery = {
                    "percent": round(b.percent),
                    "plugged": bool(b.power_plugged),
                    "minutes_left": None if b.secsleft in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN) else b.secsleft // 60,
                }
        except (AttributeError, NotImplementedError):
            pass
        now = time.time()
        net = psutil.net_io_counters()
        dt = max(now - self._last_net_t, 1e-3)
        down = (net.bytes_recv - self._last_net.bytes_recv) / dt
        up = (net.bytes_sent - self._last_net.bytes_sent) / dt
        self._last_net, self._last_net_t = net, now
        return {
            "cpu_percent": psutil.cpu_percent(None),
            "cpu_count": psutil.cpu_count(logical=True),
            "ram_percent": vm.percent,
            "ram_used_gb": (vm.total - vm.available) / 2**30,
            "ram_total_gb": vm.total / 2**30,
            "disk": disk,
            "battery": battery,
            "net_down_kbps": down / 1024,
            "net_up_kbps": up / 1024,
            "online": self.is_online(),
        }

    @staticmethod
    def is_online() -> bool:
        stats = psutil.net_if_stats()
        return any(s.isup for name, s in stats.items() if not name.lower().startswith(("lo", "loopback")))

    @staticmethod
    def network_info() -> dict[str, Any]:
        addrs = {}
        for name, items in psutil.net_if_addrs().items():
            ips = [a.address for a in items if a.family == socket.AF_INET and not a.address.startswith("127.")]
            if ips:
                addrs[name] = ips
        return {"hostname": socket.gethostname(), "interfaces": addrs}

    @staticmethod
    def top_processes(n: int = 8) -> list[dict[str, Any]]:
        procs = []
        for p in psutil.process_iter(["name", "memory_info"]):
            try:
                mem = p.info["memory_info"].rss if p.info["memory_info"] else 0
                procs.append({"name": p.info["name"] or "?", "memory_mb": mem / 2**20})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        merged: dict[str, float] = {}
        for p in procs:
            merged[p["name"]] = merged.get(p["name"], 0) + p["memory_mb"]
        return [{"name": k, "memory_mb": round(v)} for k, v in sorted(merged.items(), key=lambda x: -x[1])[:n]]

    @staticmethod
    def hardware() -> dict[str, Any]:
        info = {
            "os": f"{platform.system()} {platform.release()}",
            "cpu": platform.processor() or platform.machine(),
            "cores": psutil.cpu_count(logical=True),
            "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
            "gpu": detect_gpu(),
        }
        info["recommended_model"] = recommend_model(info["ram_gb"], info["gpu"])
        return info

    def describe(self) -> str:
        s = self.snapshot()
        parts = [
            f"CPU {s['cpu_percent']:.0f}% ({s['cpu_count']} threads)",
            f"RAM {s['ram_percent']:.0f}% used ({s['ram_used_gb']:.1f} of {s['ram_total_gb']:.1f} GB)",
            f"Disk {s['disk']['path']} {s['disk']['percent']:.0f}% used",
        ]
        if s["battery"]:
            b = s["battery"]
            parts.append(f"Battery {b['percent']}% ({'charging' if b['plugged'] else 'on battery'})")
        top = ", ".join(f"{p['name']} {p['memory_mb']} MB" for p in self.top_processes(5))
        return "[Live system data] " + "; ".join(parts) + f". Top memory users: {top}."


def detect_gpu() -> dict[str, Any] | None:
    """Best-effort NVIDIA detection via nvidia-smi (no extra packages)."""
    import shutil
    import subprocess

    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip().splitlines()
        if out:
            name, mem = [x.strip() for x in out[0].split(",")]
            return {"name": name, "vram_gb": round(int(mem) / 1024, 1)}
    except Exception:
        pass
    return None


def recommend_model(ram_gb: float, gpu: dict[str, Any] | None) -> str:
    """Pick a Qwen3 size that runs comfortably on this machine."""
    vram = (gpu or {}).get("vram_gb", 0)
    if vram >= 20:
        return "qwen3:30b"
    if vram >= 10 or ram_gb >= 32:
        return "qwen3:14b"
    if vram >= 6 or ram_gb >= 16:
        return "qwen3:8b"
    if ram_gb >= 8:
        return "qwen3:4b"
    return "qwen3:1.7b"
