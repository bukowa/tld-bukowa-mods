# Mods for The Long Dark

All of the user's mods for The Long Dark (MelonLoader, net6, IL2CPP) and the tools for analysing the
game. Layout and commands: **README.md**.

- `mods/<Name>/`: one folder per mod; shared configuration in `mods/Directory.Build.props`.
  - **ChaosLoot**: read `mods/ChaosLoot/PLAN.md` before working on it.
  - **TestRunner**: plays the `*.feature` files from `mods/<Name>/tests` in the game. Run `run-tests.bat <Name>`
    after changing a mod; the report and pictures land in `_tests/`. New behaviour needs a scenario.
- `docs/RE-NOTES.md`: findings from the game's code. Add new ones here before they get lost.
- The game folder is in `local.props` (written by `setup.ps1`). Keep machine-specific paths out of the repository.
- Log to check after every run: `<game>\MelonLoader\Latest.log`.
- `_re/` contains game code: never commit it.
- Everything in the repository is in English: docs, comments, messages, commits. The user speaks Polish.
