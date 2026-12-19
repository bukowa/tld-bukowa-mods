"""PyGhidra startup and small JVM helpers. The only module (with ghidra_*.py) touching the JVM."""

from __future__ import annotations

import ctypes
import os
import shutil
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from tldre.config import Config

_started = False


def _heap_gb() -> int:
    """TLDRE_HEAP_GB, or 60% of the RAM but at most 24 GB (what the full build was measured with)."""
    if value := os.environ.get("TLDRE_HEAP_GB"):
        return int(value)
    return max(4, min(24, int(_total_ram_gb() * 0.6)))


def _total_ram_gb() -> float:
    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
            (name, ctypes.c_uint64)
            for name in ("total", "free", "page", "page_free", "virt", "virt_free", "ext")
        ]

    status = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return 16.0
    return status.total / 2**30


def start(cfg: Config) -> None:
    """Start the JVM once per process with the Ghidra/JDK from the config."""
    global _started
    if _started:
        return
    if not cfg.ghidra_dir.is_dir():
        raise FileNotFoundError(f"Ghidra not found: {cfg.ghidra_dir} (run: tldre setup)")
    if not cfg.java_home.is_dir():
        raise FileNotFoundError(f"JDK not found: {cfg.java_home} (run: tldre setup)")
    os.environ["JAVA_HOME"] = str(cfg.java_home)
    os.environ["JAVA_HOME_OVERRIDE"] = str(cfg.java_home)
    os.environ["GHIDRA_INSTALL_DIR"] = str(cfg.ghidra_dir)
    import pyghidra

    launcher = pyghidra.HeadlessPyGhidraLauncher(install_dir=cfg.ghidra_dir)
    launcher.add_vmargs(f"-Xmx{_heap_gb()}G")
    launcher.start()
    _started = True


def jclass(name: str) -> Any:
    import jpype

    return jpype.JClass(name)


@contextmanager
def temp_project_dir() -> Iterator[Path]:
    """Dot-free temp directory (Ghidra dislikes path segments starting with a dot)."""
    path = Path(tempfile.gettempdir()) / f"tldre_ghidra_{uuid.uuid4().hex}"
    path.mkdir(parents=True)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


class ConsoleMonitor:
    """Minimal TaskMonitor-compatible object is complex in JPype; use Ghidra's ConsoleTaskMonitor."""

    @staticmethod
    def create() -> Any:
        return jclass("ghidra.util.task.ConsoleTaskMonitor")()


def analyzer_options(program: Any) -> dict[str, Any]:
    """All analyzer options (name -> current value) of a program, after initialisation."""
    manager = jclass("ghidra.app.plugin.core.analysis.AutoAnalysisManager").getAnalysisManager(
        program
    )
    manager.initializeOptions()
    options = program.getOptions("Analyzers")
    out: dict[str, Any] = {}
    for name in options.getOptionNames():
        out[str(name)] = options.getObject(name, None)
    return out
