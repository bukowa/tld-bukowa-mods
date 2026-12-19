"""Hand-verified names for IL2CPP runtime internals, per GameAssembly.dll build.

Each entry was identified from the decompiled body (strings it reaches, how generated code
uses it), not guessed. Only applied when the binary's SHA-256 matches.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

# TLD 2.61 (Unity 6000.0.60f1)
_TLD_2_61 = "508ceb989830e4d4dc38ece5c1167e18a0d6b600ce13af20d246f70802fcf0a5"

KNOWN_FUNCTIONS: dict[str, dict[int, str]] = {
    _TLD_2_61: {
        # reaches "NullReferenceException"; called after every `== NULL` check
        0x180363AD0: "il2cpp_codegen_raise_null_reference_exception",
        # reaches "IndexOutOfRangeException"; called after `length <= index`
        0x180363AE0: "il2cpp_codegen_raise_index_out_of_range_exception",
        # references "Arithmetic operation resulted in an overflow."
        0x180363A90: "il2cpp_codegen_raise_overflow_exception",
        # common tail of every raise_* helper
        0x180377CB0: "il2cpp_codegen_raise_exception",
        # bounds check + element store + GC write barrier
        0x180002510: "il2cpp_array_setref_checked",
        # allocates klass->instance_size (klass+0xf8), clears, sets klass
        0x1803B3370: "il2cpp_codegen_object_new",
        # arg: "Namespace.Type::Method" icall name; NULL -> raises MissingMethodException
        0x180379E20: "il2cpp_codegen_resolve_icall",
        # throws the class's stored initialization exception (klass+0xd8) if any
        0x180360590: "il2cpp_codegen_initialized_type_info",
    }
}

KNOWN_DATA: dict[str, dict[int, str]] = {
    _TLD_2_61: {
        0x185418100: "il2cpp_gc_write_barrier_enabled",
        0x1854834E0: "il2cpp_gc_card_table",
    }
}


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def known_for(sha256: str) -> tuple[dict[int, str], dict[int, str]]:
    return KNOWN_FUNCTIONS.get(sha256, {}), KNOWN_DATA.get(sha256, {})
