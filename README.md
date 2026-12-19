# Mods for The Long Dark

MelonLoader mods for TLD 2.61, together with the tools used to read the game's code.

| Folder | Contents |
|---|---|
| `mods/ChaosLoot` | randomizer that makes every run different (prototype, plan in `PLAN.md`) |
| `mods/TestRunner` | runs the mods' feature tests inside the game |
| `docs/RE-NOTES.md` | findings from the game's code, shared by all mods |
| `tools/re` | game analysis: Cpp2IL → Ghidra → SQLite database with pseudocode |
| `tools/game` | save backup, quick game launch, tests |
| `_re`, `_tests` | analysis output and test reports; created locally, not part of the repository |

## Setting up a new machine (Windows x64)

Requirements:
- The Long Dark on Steam and [MelonLoader](https://melonwiki.xyz) 0.7.3 (run the game once after installing it),
- [.NET SDK 10](https://dotnet.microsoft.com/download),
- for game analysis only: [uv](https://docs.astral.sh/uv/getting-started/installation/), about 8 GB of disk space and 45 minutes.

```bat
setup.bat            & rem finds the game and builds the mods
setup.bat -Re        & rem same, plus downloads Java and Ghidra (about 800 MB, checksums verified)
```

If the game is not found: `setup.bat -GameDir "D:\...\TheLongDark"`.

## Everyday use

```bat
dotnet build mods\ChaosLoot -c Release -p:Deploy=true   & rem build and copy to Mods (game must be closed)
backup-save.bat                                         & rem copy the saves to %USERPROFILE%\TLD-backup
test-game.bat                                           & rem start the test save in a window, without the menu
```

`setup.bat -TestSave sandbox22` remembers the save `test-game.bat` and `run-tests.bat` use.

## Testing in the game

```bat
run-tests.bat                    & rem tests of ChaosLoot; Steam must be running, the game must be closed
run-tests.bat ChaosLoot -Show    & rem same, with the game visible in a window
```

Needs a test save (`setup.bat -TestSave`). The game runs on a hidden desktop, so you can keep using the
computer. The report, pictures and log go to `_tests/<date>`. Saves and game settings are restored at the end.

Each mod keeps its tests in `mods/<Mod>/tests`: `*.feature` files say what should happen in plain
sentences, and methods marked `[Step("...")]` in `*.cs` files do it (example: `mods/ChaosLoot/tests`).

## Game analysis

After `setup.bat -Re` and after every game update:

```powershell
tools\re\build-all.ps1      # everything: map, C# signatures, Ghidra, database
```

Queries and details: `tools/re/README.md`.

## Adding a mod

1. Create `mods/ModName/ModName.csproj` containing `<Project Sdk="Microsoft.NET.Sdk" />`.
   Game references and deployment are shared (`mods/Directory.Build.props` and `.targets`).
2. Add `.cs` files with the `MelonInfo` and `MelonGame` attributes (example: `mods/ChaosLoot/src/Main.cs`).
3. Add `tests/ModName.Tests.csproj` modelled on ChaosLoot, and `InternalsVisibleTo("ModName.Tests")` to the mod.
4. Add both projects to `TldMods.slnx`.
