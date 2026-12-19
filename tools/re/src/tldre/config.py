"""Paths and toolchain locations. Override any of them with environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from tldre.toolchain import GHIDRA, JDK

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value) if value else default


@dataclass(frozen=True, slots=True)
class Config:
    repo_root: Path
    game_dir: Path
    work_dir: Path
    ghidra_dir: Path
    java_home: Path

    @property
    def game_assembly(self) -> Path:
        return self.game_dir / "GameAssembly.dll"

    @property
    def cpp2il_exe(self) -> Path:
        return (
            self.game_dir
            / "MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL/Cpp2IL.exe"
        )

    @property
    def toolchain_dir(self) -> Path:
        return self.work_dir / "toolchain"

    @property
    def csharp_dir(self) -> Path:
        return self.work_dir / "cs"

    @property
    def cpp2il_out(self) -> Path:
        return self.work_dir / "cpp2il"

    @property
    def map_path(self) -> Path:
        return self.work_dir / "map.jsonl"

    @property
    def map_tool_project(self) -> Path:
        return self.repo_root / "tools/re/Il2CppMap/Il2CppMap.csproj"

    @property
    def ghidra_projects(self) -> Path:
        return self.work_dir / "ghidra"

    def db_path(self, profile: str) -> Path:
        return self.work_dir / f"{profile}.sqlite"

    @property
    def bench_dir(self) -> Path:
        return self.work_dir / "bench"


def _game_dir(repo_root: Path) -> Path:
    """TLDRE_GAME_DIR, or the path setup.ps1 wrote to local.props (shared with the mods' build)."""
    if value := os.environ.get("TLDRE_GAME_DIR"):
        return Path(value)
    props = repo_root / "local.props"
    if props.is_file():
        value = ElementTree.parse(props).findtext("PropertyGroup/TheLongDarkPath")
        if value:
            return Path(value)
    raise SystemExit("Game folder unknown: run setup.ps1 in the repository root first.")


def load_config() -> Config:
    work_dir = _env_path("TLDRE_WORK_DIR", _REPO_ROOT / "_re")
    toolchain = work_dir / "toolchain"
    return Config(
        repo_root=_REPO_ROOT,
        game_dir=_game_dir(_REPO_ROOT),
        work_dir=work_dir,
        ghidra_dir=_env_path("TLDRE_GHIDRA_DIR", toolchain / GHIDRA.folder),
        java_home=_env_path("TLDRE_JAVA_HOME", toolchain / JDK.folder),
    )
