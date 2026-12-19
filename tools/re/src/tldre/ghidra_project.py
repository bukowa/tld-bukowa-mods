"""Create (import + apply map + analyze) and open Ghidra projects, one per profile."""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from tldre import ghidra_runtime as gr
from tldre.config import Config
from tldre.ghidra_apply import Log, apply_map
from tldre.globals import GlobalsMap
from tldre.known import file_sha256, known_for
from tldre.mapdata import FunctionEntry, Il2CppMap
from tldre.profiles import Profile

PROGRAM_NAME = "GameAssembly.dll"


def project_paths(cfg: Config, profile: str) -> tuple[Path, Path, Path]:
    base = cfg.ghidra_projects
    return base / f"{profile}.gpr", base / f"{profile}.rep", base / f"{profile}.meta.json"


def remove_project(cfg: Config, profile: str) -> None:
    gpr, rep, meta = project_paths(cfg, profile)
    gpr.unlink(missing_ok=True)
    meta.unlink(missing_ok=True)
    if rep.exists():
        shutil.rmtree(rep)


def configure_analyzers(program: Any, profile: Profile) -> None:
    if profile.analyzers is None:
        return
    tx = program.startTransaction(f"tldre profile {profile.name}")
    ok = False
    try:
        current = gr.analyzer_options(program)
        options = program.getOptions("Analyzers")
        unknown = [n for n, _ in profile.analyzers if n not in current]
        if unknown:
            raise ValueError(f"unknown analyzers for profile {profile.name}: {unknown}")
        if profile.only:
            for name, value in current.items():
                if "." not in name and isinstance(value, bool):
                    options.setBoolean(name, False)
        for name, enabled in profile.analyzers:
            options.setBoolean(name, enabled)
        ok = True
    finally:
        program.endTransaction(tx, ok)


def build_project(
    cfg: Config,
    profile: Profile,
    il2cpp: Il2CppMap,
    entries: list[FunctionEntry],
    *,
    globals_map: GlobalsMap | None = None,
    log: Log = print,
) -> dict[str, Any]:
    """Import GameAssembly.dll, apply the map, run the profile's analysis, save. Returns timings."""
    import pyghidra

    gr.start(cfg)
    cfg.ghidra_projects.mkdir(parents=True, exist_ok=True)
    remove_project(cfg, profile.name)
    monitor = gr.ConsoleMonitor.create()
    timings: dict[str, Any] = {"profile": profile.name}

    t0 = time.monotonic()
    with pyghidra.open_project(cfg.ghidra_projects, profile.name, create=True) as project:
        loader = pyghidra.program_loader().project(project).source(str(cfg.game_assembly))
        with loader.load() as results:
            results.save(monitor)
        timings["import_s"] = round(time.monotonic() - t0, 1)
        log(f"[{profile.name}] imported in {timings['import_s']}s")

        if globals_map is not None and profile.globals:
            il2cpp.attach_runtime_info(globals_map.statics, globals_map.vtables)
        else:
            il2cpp.attach_runtime_info({}, {})
        with pyghidra.program_context(project, f"/{PROGRAM_NAME}") as program:
            configure_analyzers(program, profile)
            t1 = time.monotonic()
            stats = apply_map(
                program,
                il2cpp,
                entries,
                signatures=profile.signatures,
                structs=profile.structs,
                globals_map=globals_map if profile.globals else None,
                known=known_for(file_sha256(cfg.game_assembly)),
                log=lambda m: log(f"[{profile.name}] {m}"),
            )
            timings["apply_s"] = round(time.monotonic() - t1, 1)
            timings["apply"] = {
                "functions": stats.functions,
                "function_errors": stats.function_errors,
                "signatures": stats.signatures,
                "signature_errors": stats.signature_errors,
                "structs": stats.structs,
                "struct_errors": stats.struct_errors,
                "generics": stats.generics,
                "generic_errors": stats.generic_errors,
                "globals": stats.globals,
                "global_errors": stats.global_errors,
            }
            if profile.analyzers is not None:
                t2 = time.monotonic()
                log(f"[{profile.name}] auto-analysis...")
                pyghidra.analyze(program, monitor)
                timings["analyze_s"] = round(time.monotonic() - t2, 1)
                log(f"[{profile.name}] analysis done in {timings['analyze_s']}s")
            else:
                timings["analyze_s"] = 0.0
            # analysis may leave `monitor` cancelled; never reuse it for saving
            program.save(f"tldre {profile.name}", gr.jclass("ghidra.util.task.TaskMonitor").DUMMY)
    timings["total_build_s"] = round(time.monotonic() - t0, 1)
    _, _, meta = project_paths(cfg, profile.name)
    meta.write_text(json.dumps(timings, indent=2), encoding="utf-8")
    return timings


@contextmanager
def open_program(cfg: Config, profile: str) -> Iterator[Any]:
    """Open an existing profile project (changes are not saved)."""
    import pyghidra

    gpr, _, _ = project_paths(cfg, profile)
    if not gpr.exists():
        raise FileNotFoundError(f"no Ghidra project for profile {profile!r}: run `tldre build`")
    gr.start(cfg)
    with (
        pyghidra.open_project(cfg.ghidra_projects, profile, create=False) as project,
        pyghidra.program_context(project, f"/{PROGRAM_NAME}") as program,
    ):
        yield program
