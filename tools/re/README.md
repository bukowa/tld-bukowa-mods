# tldre: The Long Dark (IL2CPP) → Ghidra → SQLite

A tool for reading the game's code, to know what to hook and where.

## How it works

1. **map**: Cpp2IL (shipped with MelonLoader) generates DLLs with `Address`/`FieldOffset` attributes.
   `Il2CppMap` (C#, Mono.Cecil + LibCpp2IL) turns them into:
   - `_re/map.jsonl`: types, fields with offsets, methods with RVAs and signatures,
   - `_re/globals.jsonl`: generic instances (`List<string>.Add`), metadata globals
     (`X_TypeInfo`, `X_MethodInfo`, strings), static field offsets, vtable slots.
2. **build**: Ghidra imports `GameAssembly.dll` and the map is applied:
   - functions named inside class namespaces (`Container::PopulateWithRandomGear`),
   - class structures with fields (`__this->m_LootTable`), `<Class>_c` structures with typed
     `static_fields` and a named vtable (`obj->klass->DrawRandomPrefab(...)`),
   - IL2CPP signatures (`Container *__this, ..., MethodInfo *method`),
   - labels for globals and names of runtime functions (`il2cpp_runtime_class_init_impl`,
     `il2cpp_codegen_initialize_runtime_metadata`),
   - then Ghidra's analysis runs according to the profile.
3. **extract**: functions, references (call/data), globals, fields and pseudocode go to
   `_re/<profile>.sqlite`.
4. **q**: queries against the database.

## Setup

`setup.ps1 -Re` in the repository root records the game folder and downloads JDK 25 and Ghidra 12.2
to `_re/toolchain` (pinned versions, SHA-256 verified). Cpp2IL comes from MelonLoader.
`build-all.ps1` then does everything: about 45 minutes, at idle priority, keeping the computer awake.

Environment variables for overrides: `TLDRE_GAME_DIR`, `TLDRE_WORK_DIR`, `TLDRE_GHIDRA_DIR`,
`TLDRE_JAVA_HOME`, `TLDRE_HEAP_GB` (default: 60% of RAM, at most 24).

## Usage

```powershell
cd tools\re
uv run tldre map                      # ~1 min, after every game update
uv run tldre decomp                   # C# signatures, enums and constants -> _re/cs (no method bodies)
uv run tldre build                    # Ghidra project
uv run tldre extract
uv run tldre q code Container.PopulateWithRandomGear     # --raw: without shortening
uv run tldre q refs Container.PopulateWithRandomGear     # callers
uv run tldre q calls Container.PopulateWithRandomGear    # callees
uv run tldre q sym RandomSpawn                           # find functions
uv run tldre q grep m_ChanceEmpty                        # search the pseudocode
uv run tldre q str GEAR_Rifle                            # strings and who uses them
uv run tldre q fields Container                          # fields and offsets
uv run tldre bench --profiles bare,minimal,default       # compare profiles
uv run pytest                                            # tests (without Ghidra)
```

## Analysis profiles

`uv run tldre profiles` prints the list. Comparison results are in `_re/bench/report.md`.
