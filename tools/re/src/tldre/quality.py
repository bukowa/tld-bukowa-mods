"""Readability metrics for decompiled pseudocode (pure, no Ghidra).

Lower is better for every "noise" counter; `field_access` is the only "good" counter.
`noise_score` folds them into one number per function so profiles can be compared.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields

_PATTERNS: dict[str, re.Pattern[str]] = {
    # calls/data Ghidra could not name
    "unnamed_call": re.compile(r"\bFUN_[0-9a-fA-F]{6,}\b"),
    "unnamed_data": re.compile(r"\b(?:DAT|PTR_DAT|PTR_FUN)_[0-9a-fA-F]{6,}\b"),
    # struct access via raw pointer arithmetic: *(type *)(x + 0x160)
    "raw_offset": re.compile(r"\*\s*\([^()]*\*\s*\)\s*\([^()]*\+\s*(?:0x[0-9a-fA-F]+|\d+)\s*\)"),
    # register values Ghidra could not attribute to a parameter/local
    "unaff": re.compile(r"\bunaff_\w+"),
    "in_reg": re.compile(r"\bin_(?:R|E)?[A-Z0-9]{1,4}\b|\bin_XMM\w*|\bin_stack_\w+"),
    "extraout": re.compile(r"\bextraout_\w+"),
    "undefined_type": re.compile(r"\bundefined[1-8]?\b"),
    "concat": re.compile(r"\bCONCAT\d+\b|\bSUB\d+\b|\bZEXT\d+\b|\bSEXT\d+\b"),
    "warning": re.compile(r"WARNING|halt_baddata|UNRECOVERED_JUMPTABLE|BADSPACEBASE"),
    "goto": re.compile(r"\bgoto\b"),
    # good: named struct field access
    "field_access": re.compile(r"->\s*[A-Za-z_]\w*"),
}

_WEIGHTS: dict[str, float] = {
    "unnamed_call": 1.0,
    "unnamed_data": 1.0,
    "raw_offset": 2.0,
    "unaff": 3.0,
    "in_reg": 3.0,
    "extraout": 2.0,
    "undefined_type": 0.5,
    "concat": 1.0,
    "warning": 10.0,
    "goto": 0.5,
}


@dataclass(slots=True)
class Metrics:
    lines: int = 0
    unnamed_call: int = 0
    unnamed_data: int = 0
    raw_offset: int = 0
    unaff: int = 0
    in_reg: int = 0
    extraout: int = 0
    undefined_type: int = 0
    concat: int = 0
    warning: int = 0
    goto: int = 0
    field_access: int = 0

    @property
    def noise_score(self) -> float:
        return sum(getattr(self, k) * w for k, w in _WEIGHTS.items())

    def add(self, other: Metrics) -> None:
        for f in fields(self):
            setattr(self, f.name, getattr(self, f.name) + getattr(other, f.name))

    def as_dict(self) -> dict[str, float]:
        d: dict[str, float] = dict(asdict(self))
        d["noise_score"] = self.noise_score
        return d


def measure(c_code: str) -> Metrics:
    m = Metrics(lines=c_code.count("\n") + (1 if c_code else 0))
    for key, pattern in _PATTERNS.items():
        setattr(m, key, len(pattern.findall(c_code)))
    return m


def total(codes: Iterable[str]) -> Metrics:
    acc = Metrics()
    for code in codes:
        acc.add(measure(code))
    return acc
