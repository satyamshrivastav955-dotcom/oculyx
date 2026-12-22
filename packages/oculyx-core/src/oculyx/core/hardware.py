"""What this computer has. What it can do with it is tested by `oculyx doctor`."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass
from typing import Any

import psutil


@dataclass(frozen=True)
class GpuInfo:
    name: str
    vram_total_mb: int
    vram_free_mb: int | None
    driver: str | None


@dataclass(frozen=True)
class HardwareReport:
    os: str
    machine: str
    cpu_name: str
    cpu_threads: int
    ram_total_mb: int
    gpus: tuple[GpuInfo, ...] = ()  # NVIDIA only: nothing else is supported

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_hardware() -> HardwareReport:
    return HardwareReport(
        os=platform.system(),
        machine=platform.machine(),
        cpu_name=_cpu_name(),
        cpu_threads=os.cpu_count() or 1,
        ram_total_mb=psutil.virtual_memory().total >> 20,
        gpus=parse_nvidia_smi(_run_nvidia_smi()),
    )


def _cpu_name() -> str:
    if platform.system() == "Windows":
        try:
            import winreg

            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            with key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    elif platform.system() == "Linux":
        try:
            with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if line.lower().startswith("model name"):
                        return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


def _run_nvidia_smi() -> str | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    query = "name,memory.total,memory.free,driver_version"
    try:
        out = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [exe, f"--query-gpu={query}", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    return out.stdout


def parse_nvidia_smi(text: str | None) -> tuple[GpuInfo, ...]:
    gpus: list[GpuInfo] = []
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4 or not parts[1].isdigit():
            continue
        free = int(parts[2]) if parts[2].isdigit() else None
        gpus.append(GpuInfo(parts[0], int(parts[1]), free, parts[3] or None))
    return tuple(gpus)
