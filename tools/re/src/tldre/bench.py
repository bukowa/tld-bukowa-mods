"""Compare analysis profiles: build time, decompiler success and pseudocode readability."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from tldre import db
from tldre import ghidra_project as gp
from tldre.config import Config
from tldre.extract import DecompileSettings, Log, extract
from tldre.globals import GlobalsMap
from tldre.mapdata import Il2CppMap
from tldre.profiles import PROFILES
from tldre.quality import Metrics, measure

# Classes the mod will hook: always part of the sample.
KEY_CLASSES = (
    "Container",
    "GearItem",
    "GearManager",
    "LootTableData",
    "RandomSpawnObject",
    "RadialObjectSpawner",
    "ExperienceModeManager",
    "SaveGameSystem",
)


def sample_addresses(il2cpp: Il2CppMap, size: int) -> list[int]:
    """Deterministic sample: all non-shared methods of KEY_CLASSES + a stride over Assembly-CSharp."""
    entries = [e for e in il2cpp.functions() if not e.is_shared]
    key = [e.address for e in entries if e.primary.type in KEY_CLASSES]
    rest = [
        e.address
        for e in entries
        if e.primary.asm == "Assembly-CSharp" and e.primary.type not in KEY_CLASSES
    ]
    remaining = max(0, size - len(key))
    stride = max(1, len(rest) // max(1, remaining))
    return sorted(set(key + rest[::stride][:remaining]))


def _profile_metrics(db_path: Path) -> dict[str, Any]:
    conn = sqlite3.connect(db_path)
    try:
        total = Metrics()
        ok = 0
        for (code,) in conn.execute("SELECT c_code FROM pseudocode WHERE status = 'ok'"):
            total.add(measure(code))
            ok += 1
        avg_ms = conn.execute("SELECT avg(ms) FROM pseudocode").fetchone()[0] or 0
        string_refs = conn.execute(
            "SELECT count(DISTINCT g.address) FROM globals g JOIN refs r ON r.to_addr = g.address "
            "WHERE g.kind = 'StringLiteral'"
        ).fetchone()[0]
        strings = conn.execute(
            "SELECT count(*) FROM globals WHERE kind = 'StringLiteral'"
        ).fetchone()[0]
    finally:
        conn.close()
    per_fn = {k: round(v / max(ok, 1), 2) for k, v in total.as_dict().items()}
    return {
        "per_function": per_fn,
        "avg_decompile_ms": round(avg_ms, 1),
        "string_literals_with_xrefs": f"{string_refs}/{strings}",
    }


def run_bench(
    cfg: Config,
    profile_names: Sequence[str],
    *,
    sample_size: int = 1500,
    keep: str | None = None,
    log: Log = print,
) -> Path:
    il2cpp = Il2CppMap.load(cfg.map_path)
    globals_map = GlobalsMap.load(cfg.work_dir / "globals.jsonl")
    entries = il2cpp.functions()
    addresses = sample_addresses(il2cpp, sample_size)
    log(f"bench: {len(profile_names)} profiles, sample of {len(addresses)} functions")
    cfg.bench_dir.mkdir(parents=True, exist_ok=True)
    bench_json = cfg.bench_dir / "bench.json"
    previous = json.loads(bench_json.read_text(encoding="utf-8")) if bench_json.exists() else []
    # keep earlier results of other profiles; re-run profiles replace their old entry
    results: list[dict[str, Any]] = [r for r in previous if r["profile"] not in profile_names]
    for name in profile_names:
        profile = PROFILES[name]
        log(f"bench: === {name}: {profile.description}")
        t0 = time.monotonic()
        build = gp.build_project(cfg, profile, il2cpp, entries, globals_map=globals_map, log=log)
        db_path = cfg.bench_dir / f"{name}.sqlite"
        writer = db.Writer(db_path)
        with gp.open_program(cfg, name) as program:
            ex = extract(
                program, il2cpp, globals_map, writer, addresses,
                settings=DecompileSettings(), log=log,
            )
        writer.meta({"profile": name, "sample": len(addresses)})
        writer.close()
        result = {
            "profile": name,
            "description": profile.description,
            "build": build,
            "extract": ex,
            "quality": _profile_metrics(db_path),
            "wall_s": round(time.monotonic() - t0, 1),
        }
        results.append(result)
        bench_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
        if keep != name:
            gp.remove_project(cfg, name)
        log(f"bench: {name} done: {json.dumps(result['quality']['per_function'])}")
    report = cfg.bench_dir / "report.md"
    report.write_text(render_report(results), encoding="utf-8")
    log(f"bench: report written to {report}")
    return report


_COLUMNS = (
    ("noise_score", "noise/fn"),
    ("unnamed_call", "FUN_/fn"),
    ("unnamed_data", "DAT_/fn"),
    ("raw_offset", "*(x+off)/fn"),
    ("unaff", "unaff/fn"),
    ("in_reg", "in_reg/fn"),
    ("undefined_type", "undefN/fn"),
    ("warning", "warn/fn"),
    ("field_access", "->field/fn"),
    ("lines", "lines/fn"),
)


def render_report(results: list[dict[str, Any]]) -> str:
    out = [
        "# tldre: analysis profile benchmark",
        "",
        "Lower is better for every column except `->field/fn` (named struct field accesses).",
        "",
        "| profile | analyze s | apply s | ok | timeout | error | ms/fn | strings w/ xrefs | "
        + " | ".join(label for _, label in _COLUMNS)
        + " |",
        "|" + "---|" * (8 + len(_COLUMNS)),
    ]
    for r in results:
        q = r["quality"]["per_function"]
        ex = r["extract"]
        out.append(
            f"| {r['profile']} | {r['build'].get('analyze_s', 0)} | {r['build'].get('apply_s', 0)} "
            f"| {ex['ok']} | {ex['timeout']} | {ex['error']} | {r['quality']['avg_decompile_ms']} "
            f"| {r['quality']['string_literals_with_xrefs']} | "
            + " | ".join(str(q.get(k, "")) for k, _ in _COLUMNS)
            + " |"
        )
    out += ["", "## Profiles", ""]
    out += [f"- **{r['profile']}**: {r['description']}" for r in results]
    return "\n".join(out) + "\n"
