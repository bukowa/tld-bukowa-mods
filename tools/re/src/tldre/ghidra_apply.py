"""Apply the Cpp2IL map to a Ghidra program: namespaces, structs, functions and signatures."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from tldre.ghidra_runtime import jclass
from tldre.globals import GlobalsMap
from tldre.mapdata import (
    IL2CPP_CLASS_FIELDS,
    IL2CPP_CLASS_SIZE,
    FunctionEntry,
    Il2CppMap,
    Signature,
    StructLayout,
    TypeRef,
)

Log = Callable[[str], None]


@dataclass(slots=True)
class ApplyStats:
    structs: int = 0
    struct_errors: int = 0
    functions: int = 0
    function_errors: int = 0
    signatures: int = 0
    signature_errors: int = 0
    generics: int = 0
    generic_errors: int = 0
    globals: int = 0
    global_errors: int = 0
    helpers: dict[str, str] = field(default_factory=dict)
    seconds: float = 0.0
    errors: list[str] = field(default_factory=list)

    def error(self, msg: str) -> None:
        if len(self.errors) < 30:
            self.errors.append(msg)


class _Types:
    """Builds Ghidra data types for TypeRefs; structs are created lazily and memoised."""

    def __init__(self, program: Any, il2cpp: Il2CppMap, stats: ApplyStats) -> None:
        self.dtm = program.getDataTypeManager()
        self.map = il2cpp
        self.stats = stats
        self.CategoryPath = jclass("ghidra.program.model.data.CategoryPath")
        self.StructureDataType = jclass("ghidra.program.model.data.StructureDataType")
        self.PointerDataType = jclass("ghidra.program.model.data.PointerDataType")
        self.Handler = jclass("ghidra.program.model.data.DataTypeConflictHandler")
        b = "ghidra.program.model.data."
        self.builtins: dict[str, Any] = {
            "bool": jclass(b + "BooleanDataType")(),
            "uchar": jclass(b + "UnsignedCharDataType")(),
            "char": jclass(b + "SignedCharDataType")(),
            "wchar16": jclass(b + "WideChar16DataType")(),
            "short": jclass(b + "ShortDataType")(),
            "ushort": jclass(b + "UnsignedShortDataType")(),
            "int": jclass(b + "IntegerDataType")(),
            "uint": jclass(b + "UnsignedIntegerDataType")(),
            "longlong": jclass(b + "LongLongDataType")(),
            "ulonglong": jclass(b + "UnsignedLongLongDataType")(),
            "float": jclass(b + "FloatDataType")(),
            "double": jclass(b + "DoubleDataType")(),
            "pointer": jclass(b + "PointerDataType")(),
            "void": jclass(b + "VoidDataType")(),
        }
        self._shells: dict[str, Any] = {}
        self._filled: set[str] = set()
        self._layouts: dict[str, StructLayout | None] = {}
        root = self.CategoryPath("/il2cpp")
        self.method_info = self._opaque(root, "MethodInfo")
        self.il2cpp_class = self._make_class_header(root)
        self._klass: dict[str, Any] = {}
        self.array = self._make_array(root)
        self.string = self._make_string(root)

    def _opaque(self, cat: Any, name: str) -> Any:
        s = self.StructureDataType(cat, name, 0)
        return self.dtm.addDataType(s, self.Handler.REPLACE_HANDLER)

    def _add_class_header_fields(self, s: Any) -> None:
        for name, off, kind in IL2CPP_CLASS_FIELDS:
            dt = self.builtins["pointer"] if kind == "ptr" else self.builtins[kind]
            s.replaceAtOffset(off, dt, dt.getLength(), name, None)

    def _make_class_header(self, cat: Any) -> Any:
        s = self.StructureDataType(cat, "Il2CppClass", IL2CPP_CLASS_SIZE)
        self._add_class_header_fields(s)
        return self.dtm.addDataType(s, self.Handler.REPLACE_HANDLER)

    def klass_ptr(self, full: str | None) -> Any:
        """Pointer to `<Type>_c` (typed statics + named vtable), or to plain Il2CppClass."""
        generic = self.dtm.getPointer(self.il2cpp_class)
        if full is None:
            return generic
        if full in self._klass:
            return self._klass[full]
        cl = self.map.class_layout(full)
        if cl is None:
            self._klass[full] = generic
            return generic
        try:
            cat = self.CategoryPath("/" + "/".join(cl.category))
            s = self.StructureDataType(cat, cl.name, cl.size, self.dtm)
            self._add_class_header_fields(s)
            if cl.statics is not None:
                st_db = self.dtm.addDataType(
                    self.StructureDataType(cat, cl.statics.name, 0), self.Handler.KEEP_HANDLER
                )
                self._fill(st_db, cl.statics)
                off = 0xB8
                s.replaceAtOffset(off, self.dtm.getPointer(st_db), 8, "static_fields", None)
            code_ptr = self.builtins["pointer"]
            method_ptr = self.dtm.getPointer(self.method_info)
            for name, off in cl.vtable:
                s.replaceAtOffset(off, code_ptr, 8, name, None)
                s.replaceAtOffset(off + 8, method_ptr, 8, name + "_method", None)
            db = self.dtm.addDataType(s, self.Handler.REPLACE_HANDLER)
            ptr = self.dtm.getPointer(db)
        except Exception as exc:
            self.stats.struct_errors += 1
            self.stats.error(f"class {full}: {exc}")
            ptr = generic
        self._klass[full] = ptr
        return ptr

    def _make_array(self, cat: Any) -> Any:
        s = self.StructureDataType(cat, "Il2CppArray", 0)
        ptr = self.builtins["pointer"]
        s.add(self.dtm.getPointer(self.il2cpp_class), 8, "klass", None)
        s.add(ptr, 8, "monitor", None)
        s.add(ptr, 8, "bounds", None)
        s.add(self.builtins["ulonglong"], 8, "max_length", None)
        return self.dtm.addDataType(s, self.Handler.REPLACE_HANDLER)

    def _make_string(self, cat: Any) -> Any:
        s = self.StructureDataType(cat, "Il2CppString", 0)
        s.add(self.dtm.getPointer(self.il2cpp_class), 8, "klass", None)
        s.add(self.builtins["pointer"], 8, "monitor", None)
        s.add(self.builtins["int"], 4, "length", None)
        s.add(self.builtins["wchar16"], 2, "chars", None)
        return self.dtm.addDataType(s, self.Handler.REPLACE_HANDLER)

    def layout(self, full: str) -> StructLayout | None:
        if full not in self._layouts:
            self._layouts[full] = self.map.struct_layout(full)
        return self._layouts[full]

    def shell(self, full: str) -> Any | None:
        """DB struct for a type (created empty on first use)."""
        if full in self._shells:
            return self._shells[full]
        lay = self.layout(full)
        if lay is None:
            self._shells[full] = None
            return None
        cat = self.CategoryPath("/" + "/".join(lay.category))
        s = self.StructureDataType(cat, lay.name, 0)
        db = self.dtm.addDataType(s, self.Handler.KEEP_HANDLER)
        self._shells[full] = db
        return db

    def ref(self, ref: TypeRef) -> Any | None:
        if ref.kind == "klass":
            return self.klass_ptr(ref.target)
        if ref.kind == "void":
            return self.builtins["void"]
        if ref.kind == "prim":
            return self.builtins[ref.name]
        if ref.kind == "array":
            return self.dtm.getPointer(self.array)
        if ref.kind == "ptr":
            if ref.name == "MethodInfo":
                return self.dtm.getPointer(self.method_info)
            if ref.target is not None:
                target = self.shell(ref.target)
                if target is not None:
                    return self.dtm.getPointer(target)
            if ref.name and ref.name in self.builtins:
                return self.dtm.getPointer(self.builtins[ref.name])
            return self.builtins["pointer"]
        if ref.kind == "struct" and ref.target is not None:
            return self.filled(ref.target)
        return None

    def filled(self, full: str) -> Any | None:
        """DB struct with all fields defined (value types are filled before embedding)."""
        db = self.shell(full)
        if db is None or full in self._filled:
            return db
        self._filled.add(full)
        lay = self.layout(full)
        assert lay is not None
        self._fill(db, lay)
        return db

    def _fill(self, db: Any, lay: StructLayout) -> None:
        try:
            s = self.StructureDataType(db.getCategoryPath(), db.getName(), lay.size, self.dtm)
            for f in lay.fields:
                dt = self.ref(f.ref)
                if dt is None:
                    continue
                length = f.ref.size or dt.getLength()
                if f.offset + length > lay.size:
                    continue
                s.replaceAtOffset(f.offset, dt, length, f.name, None)
            db.replaceWith(s)
            self.stats.structs += 1
        except Exception as exc:  # keep going: one broken type must not stop the run
            self.stats.struct_errors += 1
            self.stats.error(f"struct {lay.full}: {exc}")


def _namespace(program: Any, path: tuple[str, ...], cache: dict[tuple[str, ...], Any]) -> Any:
    if not path:
        return program.getGlobalNamespace()
    ns = cache.get(path)
    if ns is not None:
        return ns
    parent = _namespace(program, path[:-1], cache)
    st = program.getSymbolTable()
    SourceType = jclass("ghidra.program.model.symbol.SourceType")
    existing = st.getNamespace(path[-1], parent)
    if existing is None:
        existing = st.createClass(parent, path[-1], SourceType.IMPORTED)
    cache[path] = existing
    return existing


def _apply_signature(program: Any, func: Any, sig: Signature, types: _Types) -> None:
    ParameterImpl = jclass("ghidra.program.model.listing.ParameterImpl")
    ReturnParameterImpl = jclass("ghidra.program.model.listing.ReturnParameterImpl")
    Function = jclass("ghidra.program.model.listing.Function")
    SourceType = jclass("ghidra.program.model.symbol.SourceType")
    import jpype

    ret_dt = types.ref(sig.ret)
    if ret_dt is None:
        raise ValueError("unmapped return type")
    params = []
    for name, ref in sig.params:
        dt = types.ref(ref)
        if dt is None:
            raise ValueError(f"unmapped param {name}")
        params.append(ParameterImpl(name, dt, program, SourceType.IMPORTED))
    ret = ReturnParameterImpl(ret_dt, program)
    plist = jpype.java.util.ArrayList()
    for p in params:
        plist.add(p)
    func.updateFunction(
        "__fastcall",
        ret,
        plist,
        Function.FunctionUpdateType.DYNAMIC_STORAGE_ALL_PARAMS,
        True,
        SourceType.IMPORTED,
    )


def apply_map(
    program: Any,
    il2cpp: Il2CppMap,
    entries: list[FunctionEntry],
    *,
    signatures: bool = True,
    structs: bool = True,
    globals_map: GlobalsMap | None = None,
    known: tuple[dict[int, str], dict[int, str]] | None = None,
    log: Log = print,
) -> ApplyStats:
    """Create functions (named, namespaced) for `entries` and optionally types/signatures."""
    started = time.monotonic()
    stats = ApplyStats()
    SourceType = jclass("ghidra.program.model.symbol.SourceType")
    AddressSet = jclass("ghidra.program.model.address.AddressSet")
    DisassembleCommand = jclass("ghidra.app.cmd.disassemble.DisassembleCommand")
    CreateFunctionCmd = jclass("ghidra.app.cmd.function.CreateFunctionCmd")
    monitor = jclass("ghidra.util.task.TaskMonitor").DUMMY

    space = program.getAddressFactory().getDefaultAddressSpace()
    fm = program.getFunctionManager()
    ns_cache: dict[tuple[str, ...], Any] = {}

    tx = program.startTransaction("tldre: apply il2cpp map")
    ok = False
    try:
        types = _Types(program, il2cpp, stats) if (structs or signatures or globals_map) else None
        if structs and types is not None:
            log("structs: creating class/value-type layouts...")
            for full, t in il2cpp.types.items():
                if t.is_enum or t.is_interface:
                    continue
                types.filled(full)
            log(f"structs: {stats.structs} ok, {stats.struct_errors} errors")

        method_addresses = {e.address for e in entries}
        generics = (
            [g for a, g in sorted(globals_map.generics.items()) if a not in method_addresses]
            if globals_map is not None
            else []
        )
        log(f"functions: disassembling {len(entries)} methods + {len(generics)} generic instances...")
        entry_set = AddressSet()
        for e in entries:
            entry_set.add(space.getAddress(e.address))
        for g in generics:
            entry_set.add(space.getAddress(g.address))
        DisassembleCommand(entry_set, None, True).applyTo(program, monitor)

        log("functions: creating named functions...")
        for i, e in enumerate(entries):
            addr = space.getAddress(e.address)
            path, name = il2cpp.function_name(e)
            try:
                ns = _namespace(program, path, ns_cache)
                func = fm.getFunctionAt(addr)
                if func is None:
                    cmd = CreateFunctionCmd(name, addr, None, SourceType.IMPORTED)
                    if not cmd.applyTo(program, monitor):
                        raise RuntimeError(str(cmd.getStatusMsg()))
                    func = fm.getFunctionAt(addr)
                CreateFunctionCmd.fixupFunctionBody(program, func, monitor)
                func.setParentNamespace(ns)
                func.setName(name, SourceType.IMPORTED)
                stats.functions += 1
            except Exception as exc:
                stats.function_errors += 1
                stats.error(f"function {e.primary.qualified} @0x{e.address:x}: {exc}")
                continue
            if signatures and types is not None:
                sig = il2cpp.signature(e)
                if sig is not None:
                    try:
                        _apply_signature(program, func, sig, types)
                        stats.signatures += 1
                    except Exception as exc:
                        stats.signature_errors += 1
                        stats.error(f"signature {e.primary.qualified}: {exc}")
            if (i + 1) % 20000 == 0:
                log(f"functions: {i + 1}/{len(entries)}")

        if globals_map is not None and types is not None:
            _apply_generics(program, generics, stats, log)
            _apply_globals(program, globals_map, types, stats, log)
            _name_runtime_helpers(program, entries, globals_map, stats, log, known=known)
        ok = True
    finally:
        program.endTransaction(tx, ok)
    stats.seconds = round(time.monotonic() - started, 1)
    log(
        f"apply done in {stats.seconds}s: functions={stats.functions} "
        f"(err {stats.function_errors}), signatures={stats.signatures} "
        f"(err {stats.signature_errors}), structs={stats.structs} (err {stats.struct_errors}), "
        f"generics={stats.generics} (err {stats.generic_errors}), "
        f"globals={stats.globals} (err {stats.global_errors})"
    )
    for msg in stats.errors[:10]:
        log(f"  ! {msg}")
    return stats


def _apply_generics(program: Any, generics: list, stats: ApplyStats, log: Log) -> None:
    SourceType = jclass("ghidra.program.model.symbol.SourceType")
    CreateFunctionCmd = jclass("ghidra.app.cmd.function.CreateFunctionCmd")
    monitor = jclass("ghidra.util.task.TaskMonitor").DUMMY
    space = program.getAddressFactory().getDefaultAddressSpace()
    fm = program.getFunctionManager()
    log(f"generics: creating {len(generics)} generic instance functions...")
    for g in generics:
        addr = space.getAddress(g.address)
        try:
            func = fm.getFunctionAt(addr)
            if func is None:
                cmd = CreateFunctionCmd(g.symbol, addr, None, SourceType.IMPORTED)
                if not cmd.applyTo(program, monitor):
                    raise RuntimeError(str(cmd.getStatusMsg()))
                func = fm.getFunctionAt(addr)
            else:
                func.setName(g.symbol, SourceType.IMPORTED)
            CreateFunctionCmd.fixupFunctionBody(program, func, monitor)
            stats.generics += 1
        except Exception as exc:
            stats.generic_errors += 1
            stats.error(f"generic {g.symbol} @0x{g.address:x}: {exc}")


def _apply_globals(
    program: Any, globals_map: GlobalsMap, types: _Types, stats: ApplyStats, log: Log
) -> None:
    SourceType = jclass("ghidra.program.model.symbol.SourceType")
    DataUtilities = jclass("ghidra.program.model.data.DataUtilities")
    ClearDataMode = jclass("ghidra.program.model.data.DataUtilities$ClearDataMode")
    space = program.getAddressFactory().getDefaultAddressSpace()
    st = program.getSymbolTable()
    dtm = program.getDataTypeManager()
    class_ptr = dtm.getPointer(types.il2cpp_class)
    method_ptr = dtm.getPointer(types.method_info)
    string_ptr = dtm.getPointer(types.string)
    void_ptr = types.builtins["pointer"]
    by_kind = {
        "TypeInfo": class_ptr,
        "Type": void_ptr,
        "MethodDef": method_ptr,
        "MethodRef": method_ptr,
        "FieldInfo": void_ptr,
        "StringLiteral": string_ptr,
    }
    log(f"globals: labelling {len(globals_map.globals)} metadata globals...")
    for addr_int, g in globals_map.globals.items():
        addr = space.getAddress(addr_int)
        try:
            sym = st.createLabel(addr, g.symbol, SourceType.IMPORTED)
            sym.setPrimary()
            dt = by_kind.get(g.kind, void_ptr)
            if g.kind == "TypeInfo":
                dt = types.klass_ptr(_cecil_type_name(g.name))
            DataUtilities.createData(
                program, addr, dt, -1, ClearDataMode.CLEAR_ALL_CONFLICT_DATA,
            )
            stats.globals += 1
        except Exception as exc:
            stats.global_errors += 1
            stats.error(f"global {g.symbol} @0x{addr_int:x}: {exc}")


def _cecil_type_name(libcpp2il_name: str) -> str:
    """`System.Collections.Generic.List`1<X>` / `Outer+Inner` -> Cecil-style generic definition."""
    head = libcpp2il_name.split("<", 1)[0]
    return head.replace("+", "/")


def _is_default_name(func: Any) -> bool:
    return str(func.getSymbol().getSource()) == "DEFAULT"


def _name_function_at(program: Any, target: int, name: str, stats: ApplyStats) -> None:
    SourceType = jclass("ghidra.program.model.symbol.SourceType")
    CreateFunctionCmd = jclass("ghidra.app.cmd.function.CreateFunctionCmd")
    DisassembleCommand = jclass("ghidra.app.cmd.disassemble.DisassembleCommand")
    monitor = jclass("ghidra.util.task.TaskMonitor").DUMMY
    space = program.getAddressFactory().getDefaultAddressSpace()
    addr = space.getAddress(target)
    fm = program.getFunctionManager()
    func = fm.getFunctionAt(addr)
    if func is None:
        DisassembleCommand(addr, None, True).applyTo(program, monitor)
        CreateFunctionCmd(name, addr, None, SourceType.IMPORTED).applyTo(program, monitor)
        func = fm.getFunctionAt(addr)
    elif _is_default_name(func):
        func.setName(name, SourceType.IMPORTED)
    else:
        return
    if func is not None:
        stats.helpers[f"0x{target:x}"] = name


def _single_call_target(program: Any, start: Any, max_instructions: int = 12) -> int | None:
    """Target of the only CALL/JMP in a short exported wrapper, or None."""
    listing = program.getListing()
    ins = listing.getInstructionAt(start)
    seen = 0
    targets: list[int] = []
    while ins is not None and seen < max_instructions:
        flow = ins.getFlowType()
        if flow.isCall() or (flow.isJump() and not flow.isConditional()):
            for f in ins.getFlows() or []:
                targets.append(int(f.getOffset()))
        if flow.isTerminal() and not flow.isCall():
            break
        seen += 1
        ins = ins.getNext()
    return targets[0] if len(targets) == 1 else None


def _name_runtime_helpers(
    program: Any,
    entries: list[FunctionEntry],
    globals_map: GlobalsMap,
    stats: ApplyStats,
    log: Log,
    sample: int = 3000,
    known: tuple[dict[int, str], dict[int, str]] | None = None,
) -> None:
    """Name internal IL2CPP runtime functions.

    1. exported il2cpp_* API wrappers that just call/jump to an internal function
       -> the internal function becomes `<export>_impl`;
    2. the function most often called with a metadata global (&X_TypeInfo, &X_MethodInfo)
       in RCX -> `il2cpp_codegen_initialize_runtime_metadata`.
    """
    from collections import Counter

    DisassembleCommand = jclass("ghidra.app.cmd.disassemble.DisassembleCommand")
    monitor = jclass("ghidra.util.task.TaskMonitor").DUMMY
    st = program.getSymbolTable()
    listing = program.getListing()
    space = program.getAddressFactory().getDefaultAddressSpace()

    exported = 0
    for addr in st.getExternalEntryPointIterator():
        sym = st.getPrimarySymbol(addr)
        name = str(sym.getName()) if sym is not None else ""
        if not name.startswith("il2cpp_"):
            continue
        DisassembleCommand(addr, None, True).applyTo(program, monitor)
        target = _single_call_target(program, addr)
        if target is not None and target != int(addr.getOffset()):
            _name_function_at(program, target, f"{name}_impl", stats)
            exported += 1

    counts: Counter[int] = Counter()
    metadata = set(globals_map.globals)
    for e in entries[:: max(1, len(entries) // sample)]:
        ins = listing.getInstructionAt(space.getAddress(e.address))
        rcx_global = False
        for _ in range(80):
            if ins is None:
                break
            mnemonic = str(ins.getMnemonicString())
            if mnemonic == "LEA" and str(ins.getDefaultOperandRepresentation(0)) == "RCX":
                rcx_global = any(_operand_value(o) in metadata for o in ins.getOpObjects(1))
            elif mnemonic == "CALL":
                if rcx_global:
                    for f in ins.getFlows() or []:
                        counts[int(f.getOffset())] += 1
                rcx_global = False
            elif mnemonic in ("RET", "JMP"):
                break
            ins = ins.getNext()
    init_fn: int | None = None
    if counts:
        target, hits = counts.most_common(1)[0]
        if hits >= 10:
            init_fn = target
            _name_function_at(program, target, "il2cpp_codegen_initialize_runtime_metadata", stats)

    known_functions, known_data = known or ({}, {})
    for addr_int, name in known_functions.items():
        _name_function_at(program, addr_int, name, stats)
    SourceType = jclass("ghidra.program.model.symbol.SourceType")
    for addr_int, name in known_data.items():
        st.createLabel(space.getAddress(addr_int), name, SourceType.IMPORTED).setPrimary()
    flags = _name_method_init_flags(program, init_fn, globals_map) if init_fn else 0
    log(
        f"helpers: {len(stats.helpers)} runtime functions named ({exported} via exports, "
        f"{len(known_functions)} from the verified table), {flags} method-init flags"
    )


def _name_method_init_flags(program: Any, init_fn: int, globals_map: GlobalsMap) -> int:
    """Label `if (flag == 0) { initialize_runtime_metadata(&X); ...; flag = 1; }` flags.

    Name: `<Method>__initialized` when one method uses the flag, otherwise (an inlined
    callee's flag shared by many methods) `<first metadata symbol>__init_flag`.
    """
    SourceType = jclass("ghidra.program.model.symbol.SourceType")
    space = program.getAddressFactory().getDefaultAddressSpace()
    listing = program.getListing()
    ref_mgr = program.getReferenceManager()
    fm = program.getFunctionManager()
    st = program.getSymbolTable()
    first_meta: dict[int, int] = {}
    for ref in ref_mgr.getReferencesTo(space.getAddress(init_fn)):
        if not bool(ref.getReferenceType().isCall()):
            continue
        call = listing.getInstructionAt(ref.getFromAddress())
        if call is None:
            continue
        prev = call.getPrevious()
        meta = None
        if prev is not None and str(prev.getMnemonicString()) == "LEA":
            for o in prev.getOpObjects(1):
                v = _operand_value(o)
                if v in globals_map.globals:
                    meta = v
        ins = call.getNext()
        for _ in range(40):
            if ins is None:
                break
            m = str(ins.getMnemonicString())
            if m == "MOV" and ins.getNumOperands() == 2:
                vals = [_operand_value(o) for o in ins.getOpObjects(1)]
                if vals == [1] and "byte ptr" in str(ins.getDefaultOperandRepresentation(0)):
                    for o in ins.getOpObjects(0):
                        flag = _operand_value(o)
                        if flag is not None and flag > 0x180000000:
                            if flag not in first_meta and meta is not None:
                                first_meta[flag] = meta
                    break
            if m in ("RET", "JMP"):
                break
            ins = ins.getNext()
    named = 0
    for flag, meta in first_meta.items():
        addr = space.getAddress(flag)
        users = {
            int(f.getEntryPoint().getOffset())
            for r in ref_mgr.getReferencesTo(addr)
            if (f := fm.getFunctionContaining(r.getFromAddress())) is not None
        }
        if len(users) == 1:
            func = fm.getFunctionAt(space.getAddress(next(iter(users))))
            base = str(func.getName()) if func is not None else globals_map.globals[meta].symbol
            name = f"{base}__initialized"
        else:
            name = f"{globals_map.globals[meta].symbol}__init_flag"
        if list(st.getGlobalSymbols(name)):
            name = f"{name}_{flag & 0xFFFF:04x}"  # inlined callees share the base name
        try:
            st.createLabel(addr, name, SourceType.IMPORTED).setPrimary()
            named += 1
        except Exception:
            pass
    return named


def _operand_value(obj: Any) -> int | None:
    """Numeric value of a Scalar or Address operand object."""
    for getter in ("getUnsignedValue", "getOffset"):
        fn = getattr(obj, getter, None)
        if fn is not None:
            try:
                return int(fn())
            except Exception:
                return None
    return None
