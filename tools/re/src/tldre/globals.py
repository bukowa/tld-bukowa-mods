"""Generic method instances and metadata-usage globals from `globals.jsonl` (pure, no Ghidra)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from tldre.mapdata import deobfuscate, iter_records

MAX_NAME = 180


@dataclass(frozen=True, slots=True)
class GenericInstance:
    address: int
    names: tuple[str, ...]  # full Cpp2IL strings: "<ret> <declaring>.<method>"

    @property
    def symbol(self) -> str:
        """Short Ghidra symbol: `List<Object>.AddWithResize` (+ `__xN` when shared)."""
        name = short_method_name(self.names[0])
        if len(self.names) > 1:
            name += f"__x{len(self.names)}"
        return truncate(name)


@dataclass(frozen=True, slots=True)
class MetadataGlobal:
    address: int
    kind: str  # TypeInfo, Type, MethodDef, MethodRef, FieldInfo, StringLiteral
    name: str

    @property
    def symbol(self) -> str:
        if self.kind == "StringLiteral":
            body = re.sub(r"\W+", "_", self.name).strip("_")[:40]
            return truncate(f"StringLiteral_{body}" if body else "StringLiteral")
        if self.kind in ("TypeInfo", "Type"):
            base = simplify_type(self.name)
            return truncate(f"{base}_{'TypeInfo' if self.kind == 'TypeInfo' else 'Type'}")
        if self.kind in ("MethodDef", "MethodRef"):
            return truncate(f"{short_method_name(self.name)}_MethodInfo")
        return truncate(f"{simplify_type(self.name)}_FieldInfo")


class GlobalsMap:
    def __init__(self, records: Iterable[dict]) -> None:
        self.generics: dict[int, GenericInstance] = {}
        self.globals: dict[int, MetadataGlobal] = {}
        self.statics: dict[str, dict[str, int]] = {}  # type -> static field -> offset
        self.vtables: dict[str, list[str | None]] = {}  # type -> slot -> method name
        for o in records:
            kind = o["k"]
            if kind == "generic":
                self.generics[o["addr"]] = GenericInstance(o["addr"], tuple(o["names"]))
            elif kind == "global":
                self.globals[o["addr"]] = MetadataGlobal(o["addr"], o["kind"], o["name"])
            elif kind == "statics":
                self.statics[o["type"]] = {f["name"]: f["off"] for f in o["fields"]}
            elif kind == "vtable":
                self.vtables[o["type"]] = list(o["slots"])

    @classmethod
    def load(cls, path: Path) -> GlobalsMap:
        if not path.exists():
            return cls([])
        return cls(iter_records(path))


# --- name shortening ---------------------------------------------------------------------


def _split_top_level(text: str, sep: str) -> list[str]:
    parts, depth, cur = [], 0, []
    for ch in text:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return parts


def simplify_type(name: str) -> str:
    """`System.Collections.Generic.List`1<UnityEngine.GameObject>` -> `List<GameObject>`."""
    name = name.strip()
    lt = name.find("<")
    head, args = (name, "") if lt < 0 else (name[:lt], name[lt + 1 : name.rfind(">")])
    head = head.replace("+", "/").split(".")[-1] if "." in head else head.replace("+", "/")
    head = re.sub(r"`\d+", "", head)
    if args:
        inner = ",".join(simplify_type(a) for a in _split_top_level(args, ","))
        return f"{head}<{inner}>"
    return head


def short_method_name(full: str) -> str:
    """`System.Void System.Collections.Generic.List`1<System.Object>.Add` -> `List<Object>.Add`.

    Accepts both "<ret> <decl>.<method>" and "<decl>.<method>".
    """
    parts = _split_top_level(full.strip(), " ")
    body = parts[-1] if len(parts) > 1 else parts[0]
    # split declaring type and method at the last top-level '.'
    depth, cut = 0, -1
    for i, ch in enumerate(body):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif ch == "." and depth == 0 and i + 1 < len(body) and body[i + 1] != ".":
            cut = i
    if body.endswith("..ctor") or body.endswith("..cctor"):
        cut = body.rfind("..")
        decl, method = body[:cut], body[cut + 1 :]
    elif cut < 0:
        return re.sub(r"\s+", "", body)
    else:
        decl, method = body[:cut], body[cut + 1 :]
    return re.sub(r"\s+", "", f"{simplify_type(decl)}.{method}")


def truncate(name: str) -> str:
    name = deobfuscate(name)
    return name if len(name) <= MAX_NAME else name[: MAX_NAME - 3] + "..."
