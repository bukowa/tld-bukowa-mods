"""Analysis profiles: which Ghidra analyzers run, and how much of the map is applied.

`analyzers=None` means "skip auto-analysis entirely".
`only=True` turns every analyzer off first, then enables the listed ones.
Otherwise the listed values are applied on top of Ghidra's defaults.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Profile:
    name: str
    description: str
    analyzers: tuple[tuple[str, bool], ...] | None
    only: bool = False
    structs: bool = True
    signatures: bool = True
    globals: bool = True  # generic instances + metadata globals from globals.jsonl


_IRRELEVANT_OFF: tuple[tuple[str, bool], ...] = (
    # no debug info / resources / RTTI worth anything in an IL2CPP GameAssembly.dll
    ("PDB Universal", False),
    ("PDB MSDIA", False),
    ("DWARF", False),
    ("Embedded Media", False),
    ("WindowsResourceReference", False),
)

_MINIMAL: tuple[tuple[str, bool], ...] = (
    ("Disassemble Entry Points", True),
    ("External Entry References", True),
    ("Subroutine References", True),
    ("Windows x86 PE Exception Handling", True),
    ("Non-Returning Functions - Known", True),
    ("Call-Fixup Installer", True),
    ("Reference", True),
    ("Data Reference", True),
    ("Scalar Operand References", True),
    ("x86 Constant Reference Analyzer", True),
    ("Stack", True),
    ("Decompiler Switch Analysis", True),
    ("ASCII Strings", True),
)

PROFILES: dict[str, Profile] = {
    p.name: p
    for p in (
        Profile(
            "bare-names",
            "No auto-analysis; only named functions from the map (no types, signatures, globals).",
            analyzers=None,
            structs=False,
            signatures=False,
            globals=False,
        ),
        Profile(
            "bare-noglobals",
            "No auto-analysis; map with structs and signatures, without generics/globals.",
            analyzers=None,
            globals=False,
        ),
        Profile(
            "bare",
            "No auto-analysis; full map: structs, signatures, generic instances, globals.",
            analyzers=None,
        ),
        Profile(
            "minimal",
            "Map + small analyzer set (references, stack, PE exception data, switches).",
            analyzers=_MINIMAL,
            only=True,
        ),
        Profile(
            "minimal-noreturn",
            "minimal + discovered non-returning functions and shared return calls.",
            analyzers=(
                *_MINIMAL,
                ("Non-Returning Functions - Discovered", True),
                ("Shared Return Calls", True),
            ),
            only=True,
        ),
        Profile(
            "default",
            "Map + Ghidra default analyzers (debug-info/resource analyzers off).",
            analyzers=_IRRELEVANT_OFF,
        ),
        Profile(
            "default-noparamid",
            "default without Decompiler Parameter ID (the slowest analyzer).",
            analyzers=(*_IRRELEVANT_OFF, ("Decompiler Parameter ID", False)),
        ),
    )
}
