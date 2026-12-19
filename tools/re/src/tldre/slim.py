"""Remove IL2CPP boilerplate from pseudocode and C# to make them shorter to read."""

from __future__ import annotations

import re

_LOCAL_DECLARATION = re.compile(r"\n[ \t]*(?!return\b|goto\b)[\w:]+ \*{0,2}\w+( \[\d+\])?;(?=\n)")
_METADATA_INIT = re.compile(
    r"\n[ \t]*il2cpp_codegen_initialize_runtime_metadata\s*\([^;]*;\n[ \t]*LOCK\(\);\n[ \t]*UNLOCK\(\);"
)
_CLASS_INIT = re.compile(
    r"\n[ \t]*if \(\w+->cctor_finished_or_no_cctor == 0\) \{\n[^\n]*\n[ \t]*\}"
)
_METHOD_INIT = re.compile(
    r"\n[ \t]*if \(\w+__init\w* ==\s*'\\0'\)\s*\{\s*\w+__init\w* =\s*'\\x01';\s*\}"
)
_ICALL = re.compile(
    r"\n[ \t]*if \((DAT_\w+) == \(code \*\)0x0\) \{.*?\1 = \w+;\n[ \t]*\}", re.DOTALL
)
_WARNING = re.compile(r"\n[ \t]*/\* WARNING[^\n]*")
_BLANK_LINES = re.compile(r"\n\s*\n+")


def _name_icall(match: re.Match[str]) -> str:
    name = re.search(r'"([^"]+)"', match[0])
    return f"\n  /* icall {name[1] if name else '?'} -> {match[1]} */"


def slim(code: str) -> str:
    code = code.replace("\r", "")
    for pattern in (_METADATA_INIT, _CLASS_INIT, _METHOD_INIT):
        code = pattern.sub("", code)
    code = _ICALL.sub(_name_icall, code)
    for pattern in (_WARNING, _LOCAL_DECLARATION):
        code = pattern.sub("", code)
    return _BLANK_LINES.sub("\n", code)


_INJECTED_ATTRIBUTE = re.compile(
    r"^[ \t]*(?:\[(?:\w+: )?(?:Token|Address|FieldOffset|Attribute)\(.*\)\]|using Cpp2ILInjected;)[ \t]*\r?\n",
    re.MULTILINE,
)


def strip_attributes(csharp: str) -> str:
    """Drop the attributes Cpp2IL injects; addresses and offsets are in the database anyway."""
    return _INJECTED_ATTRIBUTE.sub("", csharp)
