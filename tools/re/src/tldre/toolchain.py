"""Pinned external tools (JDK, Ghidra): download once, verify SHA-256, unpack into the work dir."""

from __future__ import annotations

import hashlib
import os
import shutil
import time
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

Log = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    url: str
    sha256: str
    folder: str  # the archive's single top-level folder
    probe: str  # file that must exist once unpacked


JDK = Tool(
    name="JDK 25",
    url="https://github.com/adoptium/temurin25-binaries/releases/download/jdk-25.0.5.1%2B2/OpenJDK25U-jdk_x64_windows_hotspot_25.0.5.1_2.zip",
    sha256="849d380ab0a64d9098e7d3a2de28beb73841c3b255c8284f019ccd8748c5eb5b",
    folder="jdk-25.0.5.1+2",
    probe="bin/java.exe",
)
GHIDRA = Tool(
    name="Ghidra 12.2",
    url="https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/ghidra_12.2_PUBLIC_20261016.zip",
    sha256="2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67",
    folder="ghidra_12.2_PUBLIC",
    probe="Ghidra/application.properties",
)


def _long(path: Path) -> str:
    """Ghidra's tree is deep: opt out of the 260-character path limit."""
    return "\\\\?\\" + str(path.resolve()) if os.name == "nt" else str(path)


def _download(url: str, target: Path, log: Log) -> str:
    digest = hashlib.sha256()
    request = urllib.request.Request(url, headers={"User-Agent": "tldre"})
    with urllib.request.urlopen(request, timeout=60) as response, target.open("wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done, last = 0, time.monotonic()
        while chunk := response.read(1 << 20):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if time.monotonic() - last > 5:
                last = time.monotonic()
                log(f"  {done >> 20}/{total >> 20} MB")
    return digest.hexdigest()


def ensure(tool: Tool, root: Path, log: Log) -> Path:
    """Return the tool's folder, downloading and unpacking it if it is not there yet."""
    home = root / tool.folder
    if (home / tool.probe).is_file():
        log(f"{tool.name}: ok")
        return home

    root.mkdir(parents=True, exist_ok=True)
    archive = root / f"{tool.folder}.zip.part"
    staging = root / "unpack"
    try:
        log(f"{tool.name}: downloading...")
        actual = _download(tool.url, archive, log)
        if actual != tool.sha256:
            raise RuntimeError(f"{tool.name}: bad checksum {actual}, expected {tool.sha256}")
        log(f"{tool.name}: unpacking...")
        shutil.rmtree(_long(staging), ignore_errors=True)
        with zipfile.ZipFile(archive) as z:
            z.extractall(_long(staging))
        if not (staging / tool.folder / tool.probe).is_file():
            raise RuntimeError(f"{tool.name}: {tool.folder}/{tool.probe} missing from the archive")
        # Only a complete tree gets the final name, so an interrupted run is simply repeated.
        shutil.rmtree(_long(home), ignore_errors=True)
        os.replace(_long(staging / tool.folder), _long(home))
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(_long(staging), ignore_errors=True)
    log(f"{tool.name}: ready")
    return home
