"""Pure-Python Windows system telemetry & printer inspection (no third-party deps)."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import subprocess
import threading
import time
from typing import Any


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", ctypes.c_uint32),
        ("BatteryFullLifeTime", ctypes.c_uint32),
    ]


_cpu_lock = threading.Lock()
_last_cpu_times: tuple[int, int, int] | None = None
_last_cpu_percent: float = 12.0


def _ft_to_int(ft: _FILETIME) -> int:
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


def get_cpu_percent() -> float:
    global _last_cpu_times, _last_cpu_percent
    if os.name != "nt":
        return 0.0
    try:
        idle = _FILETIME()
        kernel = _FILETIME()
        user = _FILETIME()
        if not ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
        ):
            return _last_cpu_percent
        cur = (_ft_to_int(idle), _ft_to_int(kernel), _ft_to_int(user))
        with _cpu_lock:
            if _last_cpu_times is None:
                _last_cpu_times = cur
                return _last_cpu_percent
            d_idle = cur[0] - _last_cpu_times[0]
            d_kernel = cur[1] - _last_cpu_times[1]
            d_user = cur[2] - _last_cpu_times[2]
            _last_cpu_times = cur
            total = d_kernel + d_user
            if total <= 0:
                return _last_cpu_percent
            busy = max(0, total - d_idle)
            pct = round((busy / total) * 100.0, 1)
            _last_cpu_percent = max(0.0, min(100.0, pct))
            return _last_cpu_percent
    except Exception:
        return _last_cpu_percent


def get_memory_info() -> dict[str, Any]:
    if os.name != "nt":
        return {"percent": 0, "used_gb": 0.0, "total_gb": 0.0}
    try:
        stat = _MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        total_gb = round(stat.ullTotalPhys / (1024**3), 1)
        avail_gb = round(stat.ullAvailPhys / (1024**3), 1)
        used_gb = round(total_gb - avail_gb, 1)
        return {
            "percent": int(stat.dwMemoryLoad),
            "used_gb": used_gb,
            "total_gb": total_gb,
        }
    except Exception:
        return {"percent": 0, "used_gb": 0.0, "total_gb": 0.0}


def get_battery_info() -> dict[str, Any]:
    if os.name != "nt":
        return {"present": False, "percent": 100, "charging": True}
    try:
        ps = _SYSTEM_POWER_STATUS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(ps)):
            return {"present": False, "percent": 100, "charging": True}
        present = ps.BatteryFlag != 128 and ps.BatteryLifePercent <= 100
        return {
            "present": present,
            "percent": int(ps.BatteryLifePercent) if present else 100,
            "charging": ps.ACLineStatus == 1,
        }
    except Exception:
        return {"present": False, "percent": 100, "charging": True}


def get_disk_info() -> dict[str, Any]:
    try:
        usage = shutil.disk_usage("C:\\" if os.name == "nt" else "/")
        total_gb = round(usage.total / (1024**3), 1)
        used_gb = round(usage.used / (1024**3), 1)
        pct = round((usage.used / usage.total) * 100.0, 1) if usage.total else 0.0
        return {"percent": pct, "used_gb": used_gb, "total_gb": total_gb}
    except Exception:
        return {"percent": 0.0, "used_gb": 0.0, "total_gb": 0.0}


def get_uptime_seconds() -> int:
    if os.name != "nt":
        return 0
    try:
        return int(ctypes.windll.kernel32.GetTickCount64() // 1000)
    except Exception:
        return 0


def get_snapshot() -> dict[str, Any]:
    cpu = get_cpu_percent()
    mem = get_memory_info()
    disk = get_disk_info()
    battery = get_battery_info()
    return {
        "timestamp": time.time(),
        "hostname": platform.node() or "LOCAL-PC",
        "os": f"{platform.system()} {platform.release()}",
        "cpu_percent": cpu,
        "memory": mem,
        "disk": disk,
        "battery": battery,
        "uptime_seconds": get_uptime_seconds(),
    }


def list_printers() -> list[dict[str, Any]]:
    if os.name != "nt":
        return []
    cmd = (
        "Get-Printer | Select-Object Name, DriverName, PrinterStatus, Shared, "
        "@{Name='IsDefault';Expression={$_.Name -eq (Get-CimInstance Win32_Printer | "
        "Where-Object {$_.Default} | Select-Object -First 1 -ExpandProperty Name)}} "
        "| ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        raw = (proc.stdout or "").strip()
        if not raw:
            return []
        parsed = json.loads(raw)
        items = parsed if isinstance(parsed, list) else [parsed]
        return [
            {
                "name": str(item.get("Name", "")),
                "driver": str(item.get("DriverName", "")),
                "status": str(item.get("PrinterStatus", "Unknown")),
                "default": bool(item.get("IsDefault", False)),
            }
            for item in items
            if item.get("Name")
        ]
    except Exception:
        return []
