"""Hardware probe: what is this computer, and how much can it carry?

Uses only the standard library plus nvidia-smi / tegrastats when present, so it runs before any
dependency is installed (the installer calls `pbox doctor`).
"""
from __future__ import annotations

import ctypes
import os
import platform
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List


@dataclass
class Gpu:
    name: str
    mem_total_mb: int
    mem_used_mb: int = 0
    util_pct: int = 0
    temp_c: int = 0
    power_w: float = 0.0


@dataclass
class HwReport:
    os: str
    arch: str
    cpu_count: int
    ram_mb: int
    disk_free_gb: float
    jetson: str = ""
    gpus: List[Gpu] = field(default_factory=list)
    cuda: str = ""
    rig_guess: str = "generic"
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return asdict(self)


def _run(cmd: List[str], timeout: float = 5.0) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def ram_mb() -> int:
    if platform.system() == "Windows":
        class MS(ctypes.Structure):
            _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                        ("avail", ctypes.c_ulonglong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                        ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ae", ctypes.c_ulonglong)]
        m = MS()
        m.l = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))  # type: ignore[attr-defined]
        return int(m.total / 2**20)
    if platform.system() == "Darwin":
        out = _run(["sysctl", "-n", "hw.memsize"]).strip()
        if out.isdigit():
            return int(int(out) / 2**20)
    try:
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**20)
    except (ValueError, OSError, AttributeError):
        return 0


def nvidia_gpus() -> List[Gpu]:
    if not shutil.which("nvidia-smi"):
        return []
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu,power.draw",
                "--format=csv,noheader,nounits"])
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue

        def num(x, f=int):
            try:
                return f(float(x))
            except ValueError:
                return f(0)
        gpus.append(Gpu(parts[0], num(parts[1]), num(parts[2]) if len(parts) > 2 else 0,
                        num(parts[3]) if len(parts) > 3 else 0, num(parts[4]) if len(parts) > 4 else 0,
                        num(parts[5], float) if len(parts) > 5 else 0.0))
    return gpus


def apple_gpus() -> List[Gpu]:
    """Apple Silicon: the GPU shares the computer's memory, so its 'size' is the memory the whole Mac has."""
    if platform.system() != "Darwin":
        return []
    chip = _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip()
    if not chip:
        return []
    if "apple" not in chip.lower() and platform.machine().lower() not in ("arm64", "aarch64"):
        return []                                  # an Intel Mac: no GPU we can use
    return [Gpu(f"{chip} (shared memory)", ram_mb())]


def jetson_model() -> str:
    for p in ("/proc/device-tree/model", "/sys/firmware/devicetree/base/model"):
        try:
            txt = Path(p).read_text(errors="ignore").strip("\x00\n ")
            if "jetson" in txt.lower() or "orin" in txt.lower():
                return txt
        except OSError:
            continue
    return ""


def cuda_version() -> str:
    out = _run(["nvcc", "--version"])
    m = re.search(r"release ([\d.]+)", out)
    if m:
        return m.group(1)
    out = _run(["nvidia-smi"])
    m = re.search(r"CUDA Version:\s*([\d.]+)", out)
    return m.group(1) if m else ""


def guess_rig(r: HwReport) -> str:
    names = " ".join(g.name.lower() for g in r.gpus)
    if r.jetson:
        return "field"
    if platform.system() == "Darwin" and r.gpus:
        return "mac"
    if "gb10" in names or ("nvidia" in names and r.arch in ("aarch64", "arm64") and r.ram_mb > 100_000):
        return "high"
    if any(g.mem_total_mb >= 15_000 for g in r.gpus):
        return "value" if "5060" in names else "dev"
    return "generic"


def probe(path: str = ".") -> HwReport:
    du = shutil.disk_usage(path if os.path.exists(path) else ".")
    r = HwReport(os=f"{platform.system()} {platform.release()}", arch=platform.machine().lower(),
                 cpu_count=os.cpu_count() or 1, ram_mb=ram_mb(), disk_free_gb=round(du.free / 2**30, 1),
                 jetson=jetson_model(), gpus=nvidia_gpus() or apple_gpus(), cuda=cuda_version())
    r.rig_guess = guess_rig(r)
    mac = platform.system() == "Darwin"
    if mac and r.gpus:
        r.warnings.append("This is a Mac. Translation can use its built-in graphics chip, but the natural-voice "
                          "server is for NVIDIA cards, so spoken voices use the lighter backup voices.")
    elif not r.gpus and not r.jetson:
        r.warnings.append("No NVIDIA GPU found. The box will run captions on CPU only, slowly.")
    if r.disk_free_gb < 40:
        r.warnings.append(f"Only {r.disk_free_gb} GB free. A full install needs about 40 GB.")
    if r.ram_mb and r.ram_mb < 7_500:
        r.warnings.append("Less than 8 GB of memory: one language pair at most.")
    return r


# Starting points before the Pentecost Bench measures the real number on each unit.
ESTIMATE = {"field": (1, 2), "value": (3, 6), "high": (10, 14), "dev": (4, 8), "mac": (2, 4), "generic": (1, 1)}


def capacity_estimate(r: HwReport) -> Dict:
    lo, hi = ESTIMATE.get(r.rig_guess, (1, 1))
    return {"rig": r.rig_guess, "languages_low": lo, "languages_high": hi,
            "note": "Estimate. Run the Pentecost Bench on this unit for the real number."}


def telemetry() -> Dict:
    """Cheap live readings for the Conductor (called every few seconds)."""
    t: Dict = {}
    g = nvidia_gpus()
    if g:
        t["gpu"] = asdict(g[0])
    zones = Path("/sys/class/thermal")
    if zones.exists():
        temps = []
        for z in zones.glob("thermal_zone*/temp"):
            try:
                temps.append(int(z.read_text().strip()) / 1000.0)
            except (OSError, ValueError):
                pass
        if temps:
            t["max_temp_c"] = max(temps)
    return t
