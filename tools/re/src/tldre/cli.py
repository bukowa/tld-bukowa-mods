"""tldre command line.

  tldre setup                       download JDK and Ghidra (pinned, checksummed)
  tldre map                         Cpp2IL + Il2CppMap -> _re/map.jsonl, _re/globals.jsonl
  tldre decomp                      C# signatures, enums and constants -> _re/cs
  tldre build   [--profile P]       Ghidra project for a profile (import, apply map, analyze)
  tldre extract [--profile P] [--scope S]   functions/refs/pseudocode -> _re/<P>.sqlite
  tldre bench   [--profiles a,b] [--sample N] [--keep P]
  tldre q <code|sym|refs|calls|grep|str|fields|sql> <arg> [--profile P]
  tldre profiles                    list profiles
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

from tldre.config import Config, load_config
from tldre.profiles import PROFILES

DEFAULT_PROFILE = "minimal"


def _log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def cmd_setup(cfg: Config, _: argparse.Namespace) -> int:
    from tldre.toolchain import GHIDRA, JDK, ensure

    for tool in (JDK, GHIDRA):
        ensure(tool, cfg.toolchain_dir, _log)
    return 0


def cmd_decomp(cfg: Config, _: argparse.Namespace) -> int:
    source = cfg.cpp2il_out / "Assembly-CSharp.dll"
    if not source.is_file():
        print(f"{source} not found: run `tldre map` first", file=sys.stderr)
        return 1
    from tldre.slim import strip_attributes

    tools = cfg.repo_root / "tools/re"
    _log("ilspycmd: Assembly-CSharp -> C#")
    subprocess.run(["dotnet", "tool", "restore"], check=True, cwd=tools, stdout=subprocess.DEVNULL)
    cfg.csharp_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["dotnet", "ilspycmd", "-p", "-r", str(cfg.cpp2il_out), "-o", str(cfg.csharp_dir), str(source)],
        check=True,
        cwd=tools,
    )
    for path in cfg.csharp_dir.rglob("*.cs"):
        path.write_text(strip_attributes(path.read_text(encoding="utf-8-sig")), encoding="utf-8")
    return 0


def cmd_map(cfg: Config, _: argparse.Namespace) -> int:
    cfg.work_dir.mkdir(parents=True, exist_ok=True)
    _log("cpp2il: dummy DLLs with addresses/offsets...")
    subprocess.run(
        [
            str(cfg.cpp2il_exe), "--game-path", str(cfg.game_dir), "--exe-name", "tld",
            "--use-processor", "attributeinjector", "--output-as", "dummydll",
            "--output-to", str(cfg.cpp2il_out),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    tool = ["dotnet", "run", "-c", "Release", "--project", str(cfg.map_tool_project), "--"]
    _log("Il2CppMap: types/methods -> map.jsonl")
    subprocess.run([*tool, str(cfg.cpp2il_out), str(cfg.map_path)], check=True)
    _log("Il2CppMap: generics/globals/statics/vtables -> globals.jsonl")
    subprocess.run(
        [*tool, "globals", str(cfg.game_dir), str(cfg.work_dir / "globals.jsonl")], check=True
    )
    return 0


def _load_maps(cfg: Config):
    from tldre.globals import GlobalsMap
    from tldre.mapdata import Il2CppMap

    il2cpp = Il2CppMap.load(cfg.map_path)
    globals_map = GlobalsMap.load(cfg.work_dir / "globals.jsonl")
    il2cpp.attach_runtime_info(globals_map.statics, globals_map.vtables)
    return il2cpp, globals_map


def cmd_build(cfg: Config, args: argparse.Namespace) -> int:
    from tldre import ghidra_project as gp

    il2cpp, globals_map = _load_maps(cfg)
    timings = gp.build_project(
        cfg, PROFILES[args.profile], il2cpp, il2cpp.functions(), globals_map=globals_map, log=_log
    )
    _log(json.dumps(timings))
    return 0


def cmd_extract(cfg: Config, args: argparse.Namespace) -> int:
    from tldre import db
    from tldre import ghidra_project as gp
    from tldre.extract import extract, select_scope

    il2cpp, globals_map = _load_maps(cfg)
    addresses = select_scope(il2cpp, args.scope)
    _log(f"scope {args.scope!r}: {len(addresses)} functions")
    writer = db.Writer(cfg.db_path(args.profile))
    with gp.open_program(cfg, args.profile) as program:
        stats = extract(program, il2cpp, globals_map, writer, addresses, log=_log)
    writer.meta({"profile": args.profile, "scope": args.scope, **stats})
    writer.close()
    _log(f"written {cfg.db_path(args.profile)}")
    return 0


def cmd_bench(cfg: Config, args: argparse.Namespace) -> int:
    from tldre.bench import run_bench

    names = [p.strip() for p in args.profiles.split(",") if p.strip()]
    unknown = [n for n in names if n not in PROFILES]
    if unknown:
        print(f"unknown profiles: {unknown}", file=sys.stderr)
        return 2
    report = run_bench(cfg, names, sample_size=args.sample, keep=args.keep, log=_log)
    print(report.read_text(encoding="utf-8"))
    return 0


def cmd_profiles(_: Config, __: argparse.Namespace) -> int:
    for p in PROFILES.values():
        print(f"{p.name:20} {p.description}")
    return 0


def cmd_q(cfg: Config, args: argparse.Namespace) -> int:
    from tldre.db import Reader
    from tldre.slim import slim

    r = Reader(cfg.db_path(args.profile))
    what, arg = args.what, args.arg
    if what == "code":
        matches = r.resolve(arg)
        if not matches:
            print("no match")
            return 1
        for f in matches[: args.limit]:
            row = r.code(f["address"])
            print(f"// 0x{f['address']:x}  {f['name']}  ({f['size']} bytes)")
            if row is None:
                print("// (not decompiled: outside extract scope)\n")
            elif row["status"] != "ok":
                print(f"// {row['status']}: {row['error']}\n")
            else:
                print(row["c_code"] if args.raw else slim(row["c_code"]))
        return 0
    if what == "sym":
        for f in r.sym(arg, limit=args.limit):
            print(f"0x{f['address']:x}  {f['kind']:7} {f['size']:6}  {f['name']}")
        return 0
    if what in ("refs", "calls"):
        for f in r.resolve(arg)[:1]:
            print(f"// {f['name']} @ 0x{f['address']:x}")
            rows = r.callers(f["address"]) if what == "refs" else r.callees(f["address"])
            for x in rows:
                print(f"  {x['kind']:4} 0x{x['address']:x}  {x['name']}")
        return 0
    if what == "grep":
        for x in r.grep(arg, limit=args.limit):
            lines = [ln for ln in x["c_code"].splitlines() if arg in ln]
            print(f"0x{x['address']:x}  {x['name']}")
            for ln in lines[:3]:
                print(f"    {ln.strip()}")
        return 0
    if what == "str":
        for x in r.strings(arg, limit=args.limit):
            print(f"0x{x['address']:x}  {x['name']!r}  used by: {x['used_by'] or '-'}")
        return 0
    if what == "fields":
        for x in r.fields(arg):
            off = "static" if x["is_static"] else ""
            off += f" 0x{x['offset']:x}" if x["offset"] is not None else " ?"
            print(f"{x['type']}  {off:>12}  {x['ftype']} {x['name']}")
        return 0
    if what == "sql":
        for x in r.sql(arg):
            print(dict(x))
        return 0
    print(f"unknown query {what!r}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    parser = argparse.ArgumentParser(prog="tldre", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup")
    sub.add_parser("map")
    sub.add_parser("decomp")
    sub.add_parser("profiles")
    b = sub.add_parser("build")
    b.add_argument("--profile", default=DEFAULT_PROFILE, choices=sorted(PROFILES))
    e = sub.add_parser("extract")
    e.add_argument("--profile", default=DEFAULT_PROFILE, choices=sorted(PROFILES))
    e.add_argument("--scope", default="Assembly-CSharp",
                   help="all | <assembly> | class:<Type> (default: Assembly-CSharp)")
    bn = sub.add_parser("bench")
    bn.add_argument("--profiles", default=",".join(PROFILES))
    bn.add_argument("--sample", type=int, default=1500)
    bn.add_argument("--keep", default=None, help="keep this profile's Ghidra project")
    q = sub.add_parser("q")
    q.add_argument("what", choices=["code", "sym", "refs", "calls", "grep", "str", "fields", "sql"])
    q.add_argument("arg")
    q.add_argument("--profile", default=DEFAULT_PROFILE)
    q.add_argument("--limit", type=int, default=50)
    q.add_argument("--raw", action="store_true", help="code: keep IL2CPP boilerplate")
    args = parser.parse_args(argv)
    cfg = load_config()
    handler = {
        "setup": cmd_setup, "map": cmd_map, "decomp": cmd_decomp, "build": cmd_build, "extract": cmd_extract, "bench": cmd_bench,
        "q": cmd_q, "profiles": cmd_profiles,
    }[args.cmd]
    return handler(cfg, args)


if __name__ == "__main__":
    raise SystemExit(main())
