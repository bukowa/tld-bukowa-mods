"""Extract functions, references and pseudocode from a profile's Ghidra project into SQLite."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any

from tldre import db
from tldre.ghidra_runtime import jclass
from tldre.globals import GlobalsMap
from tldre.mapdata import FunctionEntry, Il2CppMap

Log = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class DecompileSettings:
    timeout_s: int = 60
    workers: int = max(1, min(12, (os.cpu_count() or 4) - 2))


class _Pool:
    """One DecompInterface per worker thread (JPype releases the GIL inside Java calls)."""

    def __init__(self, program: Any) -> None:
        self.program = program
        self.local = threading.local()
        self.lock = threading.Lock()
        self.all: list[Any] = []
        self.space = program.getAddressFactory().getDefaultAddressSpace()
        self.fm = program.getFunctionManager()

    def _decomp(self) -> Any:
        d = getattr(self.local, "d", None)
        if d is None:
            d = jclass("ghidra.app.decompiler.DecompInterface")()
            opts = jclass("ghidra.app.decompiler.DecompileOptions")()
            opts.grabFromProgram(self.program)
            opts.setMaxPayloadMBytes(512)
            d.setOptions(opts)
            d.openProgram(self.program)
            self.local.d = d
            with self.lock:
                self.all.append(d)
        return d

    def decompile(self, address: int, timeout_s: int) -> db.PseudocodeRow:
        started = time.monotonic()
        try:
            func = self.fm.getFunctionAt(self.space.getAddress(address))
            if func is None:
                return db.PseudocodeRow(address, "skipped", None, "no function", 0)
            res = self._decomp().decompileFunction(func, timeout_s, None)
            ms = int((time.monotonic() - started) * 1000)
            if res is None:
                return db.PseudocodeRow(address, "error", None, "null result", ms)
            if bool(res.isTimedOut()):
                return db.PseudocodeRow(address, "timeout", None, "timeout", ms)
            if not bool(res.decompileCompleted()):
                return db.PseudocodeRow(address, "error", None, str(res.getErrorMessage()), ms)
            return db.PseudocodeRow(address, "ok", str(res.getDecompiledFunction().getC()), None, ms)
        except Exception as exc:  # keep the pool alive
            ms = int((time.monotonic() - started) * 1000)
            self.local.d = None
            return db.PseudocodeRow(address, "error", None, f"{type(exc).__name__}: {exc}", ms)

    def dispose(self) -> None:
        for d in self.all:
            try:
                d.dispose()
            except Exception:
                pass


def decompile_many(
    program: Any, addresses: Sequence[int], settings: DecompileSettings, log: Log
) -> Iterator[db.PseudocodeRow]:
    pool = _Pool(program)
    executor = ThreadPoolExecutor(max_workers=settings.workers)
    window = settings.workers * 2
    in_flight: set[Future[db.PseudocodeRow]] = set()
    idx = done = 0
    last = time.monotonic()
    try:
        while idx < len(addresses) and len(in_flight) < window:
            in_flight.add(executor.submit(pool.decompile, addresses[idx], settings.timeout_s))
            idx += 1
        while in_flight:
            finished, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
            for fut in finished:
                done += 1
                yield fut.result()
                if idx < len(addresses):
                    in_flight.add(
                        executor.submit(pool.decompile, addresses[idx], settings.timeout_s)
                    )
                    idx += 1
            if time.monotonic() - last > 15:
                last = time.monotonic()
                log(f"decompile: {done}/{len(addresses)}")
    finally:
        executor.shutdown(wait=True, cancel_futures=True)
        pool.dispose()


def _function_rows(program: Any, il2cpp: Il2CppMap, globals_map: GlobalsMap) -> list[db.FunctionRow]:
    by_addr: dict[int, FunctionEntry] = {e.address: e for e in il2cpp.functions()}
    rows: list[db.FunctionRow] = []
    for func in program.getFunctionManager().getFunctions(True):
        addr = int(func.getEntryPoint().getOffset())
        name = str(func.getName(True))
        size = int(func.getBody().getNumAddresses())
        sig = str(func.getPrototypeString(False, False))
        entry = by_addr.get(addr)
        if entry is not None:
            m = entry.primary
            rows.append(db.FunctionRow(addr, name, "method", m.asm, m.type, m.name, size, sig))
        elif addr in globals_map.generics:
            rows.append(db.FunctionRow(addr, name, "generic", None, None, None, size, sig))
        elif name.startswith("il2cpp_"):
            rows.append(db.FunctionRow(addr, name, "helper", None, None, None, size, sig))
        else:
            rows.append(db.FunctionRow(addr, name, "other", None, None, None, size, sig))
    return rows


def _reference_rows(program: Any) -> Iterator[tuple[int, int, str]]:
    """Call and data references from every function body (RAM -> RAM, no fall-through)."""
    ref_mgr = program.getReferenceManager()
    fm = program.getFunctionManager()
    memory = program.getMemory()
    for src in ref_mgr.getReferenceSourceIterator(memory, True):
        func = fm.getFunctionContaining(src)
        if func is None:
            continue
        from_fn = int(func.getEntryPoint().getOffset())
        for ref in ref_mgr.getReferencesFrom(src):
            if not bool(ref.isMemoryReference()):
                continue
            rt = ref.getReferenceType()
            if bool(rt.isFallthrough()) or bool(rt.isFlow() and not rt.isCall()):
                continue
            kind = "call" if bool(rt.isCall()) else "data"
            yield from_fn, int(ref.getToAddress().getOffset()), kind


def select_scope(il2cpp: Il2CppMap, scope: str) -> list[int]:
    """Addresses to decompile: `all`, an assembly name, `class:<Type>` or `method:<Type.Name>`."""
    entries = il2cpp.functions()
    if scope == "all":
        return [e.address for e in entries]
    if scope.startswith("class:"):
        wanted = scope[6:]
        return [e.address for e in entries if any(m.type == wanted for m in e.methods)]
    return [e.address for e in entries if e.primary.asm == scope]


def extract(
    program: Any,
    il2cpp: Il2CppMap,
    globals_map: GlobalsMap,
    writer: db.Writer,
    addresses: Sequence[int],
    *,
    settings: DecompileSettings = DecompileSettings(),
    log: Log = print,
) -> dict[str, Any]:
    stats: dict[str, Any] = {}
    t0 = time.monotonic()
    rows = _function_rows(program, il2cpp, globals_map)
    writer.functions(rows)
    stats["functions"] = len(rows)
    log(f"extract: {len(rows)} functions")

    t1 = time.monotonic()
    refs = list(_reference_rows(program))
    writer.refs(refs)
    stats["refs_call"] = sum(1 for r in refs if r[2] == "call")
    stats["refs_data"] = sum(1 for r in refs if r[2] == "data")
    stats["refs_s"] = round(time.monotonic() - t1, 1)
    log(f"extract: {stats['refs_call']} call refs, {stats['refs_data']} data refs")

    writer.globals(
        (g.address, g.kind, g.name, g.symbol) for g in globals_map.globals.values()
    )
    writer.fields(
        (t.full, f.name, (il2cpp.statics.get(t.full, {}).get(f.name) if f.is_static else f.offset),
         f.type, int(f.is_static))
        for t in il2cpp.types.values()
        for f in t.fields
        if not f.is_literal
    )
    writer.commit()

    t2 = time.monotonic()
    counts = {"ok": 0, "timeout": 0, "error": 0, "skipped": 0}
    batch: list[db.PseudocodeRow] = []
    for row in decompile_many(program, list(addresses), settings, log):
        counts[row.status] += 1
        batch.append(row)
        if len(batch) >= 500:
            writer.pseudocode(batch)
            batch.clear()
    writer.pseudocode(batch)
    writer.commit()
    stats.update(counts)
    stats["decompile_s"] = round(time.monotonic() - t2, 1)
    stats["total_s"] = round(time.monotonic() - t0, 1)
    log(
        f"extract: decompiled {len(addresses)} in {stats['decompile_s']}s "
        f"(ok={counts['ok']} timeout={counts['timeout']} error={counts['error']})"
    )
    return stats
