"""Pure model of the Cpp2IL map (no Ghidra): types, methods, sizes, names and signatures.

Everything here is testable without a JVM. The Ghidra layer only turns the descriptors
produced here (TypeRef, StructLayout, Signature) into real Ghidra objects.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

IMAGE_BASE = 0x180000000
OBJECT_HEADER_SIZE = 0x10  # Il2CppObject: klass*, monitor*
POINTER_SIZE = 8

# Il2CppClass (Unity 6000.0 / metadata v31, x64). Only fields confirmed from generated code;
# the per-class vtable (VirtualInvokeData {methodPtr, method}) starts right after the header.
IL2CPP_CLASS_SIZE = 0x138
IL2CPP_CLASS_FIELDS: tuple[tuple[str, int, str], ...] = (
    ("static_fields", 0xB8, "ptr"),
    ("typeHierarchy", 0xC8, "ptr"),
    ("cctor_finished_or_no_cctor", 0xE4, "int"),
    ("typeHierarchyDepth", 0x130, "uchar"),
)
VTABLE_ENTRY_SIZE = 0x10

# name -> (ghidra builtin name, size)
PRIMITIVES: dict[str, tuple[str, int]] = {
    "System.Boolean": ("bool", 1),
    "System.Byte": ("uchar", 1),
    "System.SByte": ("char", 1),
    "System.Char": ("wchar16", 2),
    "System.Int16": ("short", 2),
    "System.UInt16": ("ushort", 2),
    "System.Int32": ("int", 4),
    "System.UInt32": ("uint", 4),
    "System.Int64": ("longlong", 8),
    "System.UInt64": ("ulonglong", 8),
    "System.Single": ("float", 4),
    "System.Double": ("double", 8),
    "System.IntPtr": ("pointer", 8),
    "System.UIntPtr": ("pointer", 8),
}


@dataclass(frozen=True, slots=True)
class FieldInfo:
    name: str
    type: str
    is_value_type: bool
    is_static: bool
    is_literal: bool
    offset: int | None


@dataclass(slots=True)
class TypeInfo:
    full: str
    asm: str
    ns: str
    name: str
    decl: str | None
    base: str | None
    is_value_type: bool
    is_enum: bool
    enum_underlying: str | None
    is_interface: bool
    is_generic: bool
    fields: list[FieldInfo]


@dataclass(frozen=True, slots=True)
class ParamInfo:
    name: str
    type: str
    is_value_type: bool
    is_byref: bool


@dataclass(frozen=True, slots=True)
class MethodInfo:
    asm: str
    type: str
    name: str
    rva: int | None
    length: int | None
    is_static: bool
    is_ctor: bool
    is_generic: bool
    ret: str
    ret_is_value_type: bool
    params: tuple[ParamInfo, ...]

    @property
    def qualified(self) -> str:
        return f"{self.type}::{self.name}"


# --- type references used for fields / signatures -------------------------------------------


@dataclass(frozen=True, slots=True)
class TypeRef:
    """What a .NET type becomes in Ghidra.

    kind:
      void      - void
      prim      - builtin `name` (bool, int, float, ...) of `size` bytes
      ptr       - pointer to struct `target` (type full name) or to void when target is None
      array     - pointer to Il2CppArray of `target` element (full name or None)
      struct    - value type `target` embedded by value (`size` bytes)
      unknown   - value type of unknown layout (`size` None): cannot be used safely
    """

    kind: str
    name: str = ""
    size: int | None = None
    target: str | None = None


VOID = TypeRef("void", "void", 0)
OBJECT_PTR = TypeRef("ptr", target="System.Object", size=POINTER_SIZE)


@dataclass(frozen=True, slots=True)
class StructField:
    name: str
    offset: int
    ref: TypeRef


@dataclass(frozen=True, slots=True)
class StructLayout:
    full: str
    category: tuple[str, ...]
    name: str
    size: int
    fields: tuple[StructField, ...]
    is_value_type: bool


@dataclass(frozen=True, slots=True)
class ClassLayout:
    """`<Type>_c`: Il2CppClass header + typed static_fields pointer + named vtable."""

    full: str
    category: tuple[str, ...]
    name: str  # "<Type>_c"
    statics: StructLayout | None  # "<Type>_StaticFields"
    vtable: tuple[tuple[str, int], ...]  # (field name, offset) for methodPtr; +8 is MethodInfo*

    @property
    def size(self) -> int:
        return IL2CPP_CLASS_SIZE + VTABLE_ENTRY_SIZE * len(self.vtable)


@dataclass(frozen=True, slots=True)
class Signature:
    ret: TypeRef
    params: tuple[tuple[str, TypeRef], ...]


@dataclass(slots=True)
class FunctionEntry:
    """One native function (RVA) and every managed method compiled to it."""

    rva: int
    methods: list[MethodInfo] = field(default_factory=list)

    @property
    def address(self) -> int:
        return IMAGE_BASE + self.rva

    @property
    def primary(self) -> MethodInfo:
        return self.methods[0]

    @property
    def is_shared(self) -> bool:
        return len(self.methods) > 1


# --- loading ---------------------------------------------------------------------------------


def iter_records(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def _type_from_record(o: dict) -> TypeInfo:
    return TypeInfo(
        full=o["full"],
        asm=o["asm"],
        ns=o["ns"] or "",
        name=o["name"],
        decl=o.get("decl"),
        base=o.get("base"),
        is_value_type=bool(o["vt"]),
        is_enum=bool(o["enum"]),
        enum_underlying=o.get("eu"),
        is_interface=bool(o.get("iface")),
        is_generic=bool(o.get("gen")),
        fields=[
            FieldInfo(
                name=f["name"],
                type=f["type"],
                is_value_type=bool(f["vt"]),
                is_static=bool(f["st"]),
                is_literal=bool(f["lit"]),
                offset=f["off"],
            )
            for f in o["fields"]
        ],
    )


def _method_from_record(o: dict) -> MethodInfo:
    return MethodInfo(
        asm=o["asm"],
        type=o["type"],
        name=o["name"],
        rva=o["rva"],
        length=o["len"],
        is_static=bool(o["st"]),
        is_ctor=bool(o["ctor"]),
        is_generic=bool(o["gen"]),
        ret=o["ret"],
        ret_is_value_type=bool(o["retvt"]),
        params=tuple(
            ParamInfo(p["name"], p["type"], bool(p["vt"]), bool(p["byref"])) for p in o["pars"]
        ),
    )


class Il2CppMap:
    def __init__(self, records: Iterable[dict]) -> None:
        self.types: dict[str, TypeInfo] = {}
        self.methods: list[MethodInfo] = []
        for o in records:
            if o["k"] == "type":
                t = _type_from_record(o)
                self.types[t.full] = t
            elif o["k"] == "method":
                self.methods.append(_method_from_record(o))
        self._size_cache: dict[str, int | None] = {}
        self.statics: dict[str, dict[str, int]] = {}
        self.vtables: dict[str, list[str | None]] = {}

    def attach_runtime_info(
        self, statics: dict[str, dict[str, int]], vtables: dict[str, list[str | None]]
    ) -> None:
        """Static field offsets and vtable slot names (from globals.jsonl, LibCpp2IL)."""
        self.statics = statics
        self.vtables = vtables

    @classmethod
    def load(cls, path: Path) -> Il2CppMap:
        return cls(iter_records(path))

    # -- functions --------------------------------------------------------------------------

    def functions(self) -> list[FunctionEntry]:
        by_rva: dict[int, FunctionEntry] = {}
        for m in self.methods:
            if m.rva is None:
                continue
            entry = by_rva.get(m.rva)
            if entry is None:
                entry = by_rva[m.rva] = FunctionEntry(m.rva)
            entry.methods.append(m)
        return sorted(by_rva.values(), key=lambda e: e.rva)

    # -- naming -----------------------------------------------------------------------------

    def namespace_path(self, type_full: str) -> tuple[str, ...]:
        """Ghidra namespace path for a type: namespace parts + declaring types + the type."""
        chain: list[TypeInfo] = []
        cur = self.types.get(type_full)
        while cur is not None:
            chain.append(cur)
            cur = self.types.get(cur.decl) if cur.decl else None
        if not chain:
            return tuple(sanitize(p) for p in _split_full_name(type_full))
        outer = chain[-1]
        parts = [p for p in outer.ns.split(".") if p] if outer.ns else []
        parts.extend(t.name for t in reversed(chain))
        return tuple(sanitize(p) for p in parts)

    def function_name(self, entry: FunctionEntry) -> tuple[tuple[str, ...], str]:
        """(namespace path, symbol name) for a native function."""
        m = entry.primary
        if not entry.is_shared:
            return self.namespace_path(m.type), sanitize(m.name)
        names = {x.name for x in entry.methods}
        types = {x.type for x in entry.methods}
        if len(types) == 1:
            return self.namespace_path(m.type), sanitize(m.name) + f"__shared{len(entry.methods)}"
        base = m.name if len(names) == 1 else "shared"
        return ("il2cpp_shared",), sanitize(base) + f"_{len(entry.methods)}x"

    # -- types ------------------------------------------------------------------------------

    def type_ref(self, type_name: str, is_value_type: bool) -> TypeRef:
        if type_name == "System.Void":
            return VOID
        if type_name.endswith("&") or type_name.endswith("*"):
            inner = type_name[:-1]
            inner_ref = self.type_ref(inner, self._is_value(inner))
            if inner_ref.kind in ("ptr", "array"):
                return TypeRef("ptr", target=None, size=POINTER_SIZE)
            if inner_ref.kind == "struct":
                return TypeRef("ptr", target=inner, size=POINTER_SIZE)
            if inner_ref.kind == "prim":
                return TypeRef("ptr", name=inner_ref.name, target=None, size=POINTER_SIZE)
            return TypeRef("ptr", target=None, size=POINTER_SIZE)
        if type_name.endswith("[]"):
            elem = type_name[:-2]
            return TypeRef("array", target=elem if elem in self.types else None, size=POINTER_SIZE)
        prim = PRIMITIVES.get(type_name)
        if prim is not None:
            return TypeRef("prim", prim[0], prim[1])
        t = self.types.get(type_name)
        if t is not None and t.is_enum:
            under = PRIMITIVES.get(t.enum_underlying or "System.Int32", ("int", 4))
            return TypeRef("prim", under[0], under[1])
        if is_value_type:
            size = self.value_type_size(type_name)
            if size is None:
                return TypeRef("unknown", size=None, target=type_name)
            return TypeRef("struct", target=type_name, size=size)
        # Reference type. Unknown names (generic parameters like `T`, unresolved types)
        # become System.Object*.
        target = _generic_definition(type_name)
        if target not in self.types:
            target = "System.Object" if "System.Object" in self.types else None
        return TypeRef("ptr", target=target, size=POINTER_SIZE)

    def _is_value(self, type_name: str) -> bool:
        t = self.types.get(type_name)
        return bool(t and t.is_value_type) or type_name in PRIMITIVES

    def value_type_size(self, type_name: str) -> int | None:
        if type_name in self._size_cache:
            return self._size_cache[type_name]
        self._size_cache[type_name] = None  # recursion guard
        size = self._compute_value_type_size(type_name)
        self._size_cache[type_name] = size
        return size

    def _compute_value_type_size(self, type_name: str) -> int | None:
        prim = PRIMITIVES.get(type_name)
        if prim is not None:
            return prim[1]
        t = self.types.get(type_name)
        if t is None or not t.is_value_type or t.is_generic:
            return None
        if t.is_enum:
            return PRIMITIVES.get(t.enum_underlying or "System.Int32", ("int", 4))[1]
        end = 0
        align = 1
        for f in t.fields:
            if f.is_static or f.is_literal:
                continue
            if f.offset is None:
                return None
            ref = self.type_ref(f.type, f.is_value_type)
            if ref.size is None:
                return None
            end = max(end, f.offset + ref.size)
            align = max(align, min(ref.size, 8) if ref.kind != "struct" else 8)
        if end == 0:
            return 1
        return _align(end, align)

    def struct_layout(self, type_full: str) -> StructLayout | None:
        """Instance layout for a class (with base fields and object header) or value type."""
        t = self.types.get(type_full)
        if t is None or t.is_enum or t.is_interface:
            return None
        fields: list[StructField] = []
        if not t.is_value_type:
            fields.append(StructField("klass", 0, TypeRef("klass", target=type_full, size=8)))
            fields.append(StructField("monitor", 8, TypeRef("ptr", target=None, size=8)))
        chain: list[TypeInfo] = []
        cur: TypeInfo | None = t
        seen: set[str] = set()
        while cur is not None and cur.full not in seen:
            seen.add(cur.full)
            chain.append(cur)
            if cur.is_value_type:
                break
            cur = self.types.get(_generic_definition(cur.base)) if cur.base else None
        end = 0 if t.is_value_type else OBJECT_HEADER_SIZE
        for ti in reversed(chain):
            own = [f for f in ti.fields if not f.is_static and not f.is_literal]
            if own and all(f.offset is None for f in own):
                # Open generic definitions have no offsets from Cpp2IL: lay them out
                # sequentially with natural alignment (what IL2CPP does for shared
                # reference-type instantiations).
                for f in own:
                    ref = self.type_ref(f.type, f.is_value_type)
                    if ref.size is None:
                        break
                    off = _align(end, min(ref.size, 8) if ref.kind != "struct" else 8)
                    fields.append(StructField(sanitize(f.name), off, ref))
                    end = off + ref.size
                continue
            for f in own:
                if f.offset is None:
                    continue
                ref = self.type_ref(f.type, f.is_value_type)
                if ref.kind == "unknown":
                    end = max(end, f.offset + 1)
                    continue
                fields.append(StructField(sanitize(f.name), f.offset, ref))
                end = max(end, f.offset + (ref.size or 1))
        fields.sort(key=lambda x: x.offset)
        deduped: list[StructField] = []
        last_end = 0
        for f in fields:
            if f.offset < last_end:
                continue  # overlapping (explicit layout / union); keep the first one
            deduped.append(f)
            last_end = f.offset + (f.ref.size or 1)
        size = last_end
        if t.is_value_type:
            size = self.value_type_size(type_full) or last_end or 1
        else:
            size = max(_align(last_end, 8), OBJECT_HEADER_SIZE)
        ns_path = self.namespace_path(type_full)
        return StructLayout(
            full=type_full,
            category=("il2cpp", *ns_path[:-1]),
            name=ns_path[-1],
            size=size,
            fields=tuple(deduped),
            is_value_type=t.is_value_type,
        )

    def has_class_layout(self, type_full: str) -> bool:
        return type_full in self.statics or type_full in self.vtables

    def class_layout(self, type_full: str) -> ClassLayout | None:
        """Per-class Il2CppClass view, or None when nothing type-specific is known."""
        type_full = _generic_definition(type_full)
        if not self.has_class_layout(type_full):
            return None
        ns_path = self.namespace_path(type_full)
        statics = self._statics_layout(type_full, ns_path)
        vtable: list[tuple[str, int]] = []
        used: set[str] = set()
        for slot, method in enumerate(self.vtables.get(type_full, [])):
            name = sanitize(method) if method else f"slot{slot}"
            if name in used:
                name = f"{name}_slot{slot}"
            used.add(name)
            vtable.append((name, IL2CPP_CLASS_SIZE + VTABLE_ENTRY_SIZE * slot))
        return ClassLayout(
            full=type_full,
            category=("il2cpp", *ns_path[:-1]),
            name=f"{ns_path[-1]}_c",
            statics=statics,
            vtable=tuple(vtable),
        )

    def _statics_layout(self, type_full: str, ns_path: tuple[str, ...]) -> StructLayout | None:
        offsets = self.statics.get(type_full)
        t = self.types.get(type_full)
        if not offsets or t is None:
            return None
        fields: list[StructField] = []
        for f in t.fields:
            if not f.is_static or f.is_literal or f.name not in offsets:
                continue
            ref = self.type_ref(f.type, f.is_value_type)
            if ref.kind == "unknown" or ref.size is None:
                continue
            fields.append(StructField(sanitize(f.name), offsets[f.name], ref))
        fields.sort(key=lambda x: x.offset)
        deduped: list[StructField] = []
        end = 0
        for f in fields:
            if f.offset < end:
                continue
            deduped.append(f)
            end = f.offset + (f.ref.size or 1)
        if not deduped:
            return None
        return StructLayout(
            full=type_full + "::StaticFields",
            category=("il2cpp", *ns_path[:-1]),
            name=f"{ns_path[-1]}_StaticFields",
            size=_align(end, 8),
            fields=tuple(deduped),
            is_value_type=True,
        )

    def signature(self, entry: FunctionEntry) -> Signature | None:
        """IL2CPP native signature: [__this], params..., MethodInfo* method. None if unsafe."""
        if entry.is_shared:
            return None
        m = entry.primary
        if m.is_generic:
            return None
        params: list[tuple[str, TypeRef]] = []
        if not m.is_static:
            owner = self.types.get(m.type)
            if owner is None or owner.is_generic:
                this_ref = TypeRef("ptr", target=None, size=POINTER_SIZE)
            else:
                this_ref = TypeRef("ptr", target=m.type, size=POINTER_SIZE)
            params.append(("__this", this_ref))
        for p in m.params:
            ref = self.type_ref(p.type, p.is_value_type and not p.is_byref)
            if ref.kind in ("unknown", "void"):
                return None
            params.append((_param_name(p.name, len(params)), ref))
        params.append(("method", TypeRef("ptr", name="MethodInfo", target=None, size=POINTER_SIZE)))
        ret = self.type_ref(m.ret, m.ret_is_value_type)
        if ret.kind == "unknown":
            return None
        return Signature(ret=ret, params=tuple(params))


# --- helpers ---------------------------------------------------------------------------------

_SANITIZE_RE = re.compile(r"[\s:]+")
_INVISIBLE = {"Cf", "Cc", "Co", "Cn", "Zl", "Zp"}


def deobfuscate(name: str) -> str:
    """Replace each run of invisible/format Unicode chars (obfuscated names) with obf_<hash>."""
    if name.isascii():
        return name
    out: list[str] = []
    run: list[str] = []

    def flush() -> None:
        if run:
            digest = hashlib.md5("".join(run).encode("utf-8")).hexdigest()[:8]
            out.append(f"obf_{digest}")
            run.clear()

    for ch in name:
        if unicodedata.category(ch) in _INVISIBLE:
            run.append(ch)
        else:
            flush()
            out.append(ch)
    flush()
    return "".join(out)


def sanitize(name: str) -> str:
    cleaned = _SANITIZE_RE.sub("_", deobfuscate(name))
    return cleaned or "_"


def _param_name(name: str, index: int) -> str:
    n = sanitize(name) if name else ""
    if not n or n in {"method", "__this"}:
        return f"p{index}"
    return n


def _align(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


def _generic_definition(type_name: str) -> str:
    """`System.Collections.Generic.List`1<X>` -> `System.Collections.Generic.List`1`."""
    idx = type_name.find("<")
    return type_name if idx < 0 else type_name[:idx]


def _split_full_name(type_full: str) -> list[str]:
    head, _, _ = type_full.partition("<")
    parts = head.replace("/", ".").split(".")
    return [p for p in parts if p]


def group_by_assembly(entries: Iterable[FunctionEntry]) -> dict[str, list[FunctionEntry]]:
    out: dict[str, list[FunctionEntry]] = defaultdict(list)
    for e in entries:
        out[e.primary.asm].append(e)
    return out
