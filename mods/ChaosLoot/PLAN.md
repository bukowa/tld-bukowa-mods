# ChaosLoot: project plan (working title)

Goal: a mod for The Long Dark that makes **every playthrough different**. No more knowing that "the
hatchet is always in workshop X" or "this house always has matches". It should work on every
difficulty, above all on Interloper and Trespasser.

Guiding principle: **random but fair**. Randomness should create interesting decisions ("Mystery Lake
is picked clean this time, I'll go elsewhere"), not unwinnable situations.

> Status (2026-12-19): the prototype of mechanic C is in `mods/ChaosLoot/src/` (F8 goes to a test
> house, F9 scatters the items in a building, F10 undoes it) and **works in game** (CampOffice,
> results in `docs/RE-NOTES.md`). The rest is a plan.
> Build and deploy: `dotnet build mods\ChaosLoot -c Release -p:Deploy=true` in the repository root.
> Save backup: `backup-save.bat`.

### Decisions (2026-12-18)
- **No dependencies on other mods**: no ModSettings, no ModData. The mod needs only MelonLoader.
- **Configuration from an `.ini` file** (`UserData\ChaosLoot.ini`, own simple parser, created with
  defaults on first run). No in-game menu. The user sets chances and limits there.
- **No guaranteed spawns**: every place that can be randomised is randomised. No "X is always here"
  and no guaranteed minimum.

---

## 1. Environment (checked 2026-12-18)

| What | Value |
|---|---|
| Game | folder from `local.props`, TLD **2.61**, Unity 6000.0.60f1, IL2CPP |
| Loader | MelonLoader **0.7.3**, net6 runtime |
| Log | `<game>\MelonLoader\Latest.log` |
| Game class proxies | `<game>\MelonLoader\Il2CppAssemblies\` (generated for 2.61) |
| ModSettings | **2.2.6**, DigitalzombieTLD fork: https://github.com/DigitalzombieTLD/ModSettings/releases (2.2.6 = "TLD 2.61 fix") |
| ModData | **1.6.5**, MonsieurMeh fork: https://github.com/monsieurmeh/ModData/releases (the dommrogers original ends at 1.5.5) |
| .NET SDK | 10.0.301 (project target: net6.0) |
| Other mods in use | `TheLongDevelopment.dll` (new regions, folder `Mods\TLDev`), at times `Trespasser.dll` |

Note: the original `zeobviouslyfakeacc/ModSettings` and `dommrogers/ModData` repositories are out of
date and their versions do not work with TLD 2.61.

---

## 2. Reference: TrespasserMod

[TrespasserMod](https://github.com/monsieurmeh/TrespasserMod) is a working mod that already modifies
loot. Useful parts:

- `Loot/LootManager.cs` + `Patches/LootPatches.cs`: proven loot hooks:
  - `GearItem.ManualStart` (Postfix): every item in the world at start; it can be hidden, moved or
    replaced here;
  - `Container.Start`, `Container.PopulateWithRandomGear`, `Container.PopulateWithScriptedGear`:
    container contents (`m_GearToInstantiate`);
  - `RandomSpawnObject.m_NumObjectsToEnableByLevel`: how many objects a random spawner enables at a
    given resource level;
  - `RadialObjectSpawner.GetNextPrefabToSpawn`: sticks, stones, plants etc.;
  - `OnLoadSceneData(isSceneRestored)`: **roll only on the first visit to a scene**, never when
    loading a save (otherwise loot could be rerolled by reloading).
- `Sandbox/SandboxConfigManager.cs`: game modes (`ExperienceModeManager`, `SandboxConfig`,
  `ExperienceMode`): where difficulty parameters and starting regions come from.
- `Settings.cs`, `Stats/*`, `Data/*`: examples of ModSettings and ModData, which we do not use.

Useful tools:
- **UnityExplorerTLD** (https://github.com/DigitalzombieTLD/UnityExplorerTLD/): inspect scene objects
  and components while playing;
- **tldre** (`tools/re`, our own, see `tools/re/README.md`): Cpp2IL + LibCpp2IL → Ghidra (headless,
  pyghidra) → SQLite. Readable pseudocode of game methods with names of classes, fields, static
  fields, vtables, generics and strings, plus the queries `tldre q code/refs/calls/grep/str/fields`.
  `setup.ps1 -Re` downloads Ghidra and the JDK. Output goes to `_re/`.
- **Developer Console** (mod): teleport, item spawning, testing.

---

## 3. What already exists, to avoid duplication

From tldmods.net (full list: `https://tldmods.net/api.json?details`):

| Mod | What it does | Conclusion |
|---|---|---|
| [Randomize Interloper Rare Spawns](https://github.com/TLD-Mods/RandomizeInterloperRareSpawns) | 6 rare tools at hand-placed points | Limited, the points can be memorised. We go wider. |
| [Reduced Loot](https://github.com/Fuar11/ReducedLoot) | randomly removes items on the first visit to a scene | Removal only, does not move anything. Similar pattern to ours. |
| [Rare-Exclusive Loot](https://github.com/Thekillergreece/Rare-ExclusiveLoot) | bunker and trader items rarely appear in the world | — |
| [Randomizer: Transitions](https://github.com/HAHAYOUDEAD/Randomizer) | random transitions between scenes | Different scope, may work alongside ours. The name "Randomizer" is taken. |
| [All Random Layouts At Once](https://github.com/RomainDeschampsFR/AllRandomLayoutsAtOnce) | all random layout variants at once | Interesting complement. |
| [Dynamic World](https://github.com/Fuar11/DynamicWorld) | random events (e.g. earthquakes) | — |
| [Expanded Ai Framework](https://github.com/monsieurmeh/ExpandedAiFramework) | wandering, ambushing and tracking wolves | For random threats, better to recommend this mod than to write our own. |
| [Predator Spawn Selector](https://github.com/moosemeat817/PredatorSpawnSelector) | predators per region | — |
| [GearSpawner](https://github.com/ds5678/GearSpawner) (now in ModComponent) | adds items at given scene coordinates, with a chance | Fixed, hand-written coordinates only. |

**Random places on surfaces (mechanic C), checked 2026-12-19:** in the descriptions of 342 mods on
tldmods.net and on GitHub we found no mod or framework that does this. We write it ourselves.

---

## 4. Mechanics (to choose from and prioritise)

### A. Run seed (foundation)
- **Established from the code (2026-12-19)**: the game has its own seed,
  `SceneTransitionData.m_GameRandomSeed`, rolled for a new game and kept in the save. We use it
  instead of a file of our own. Details: `docs/RE-NOTES.md`.
- Every random decision follows from the seed, the scene and the object's identity, so it is
  deterministic. This gives reproducibility for debugging and makes it possible to share a seed
  ("play my seed").
- The seed is visible e.g. in the pause menu or the log, and can optionally be entered for a new game.

### B. Region wealth
- For a new game every region gets a loot multiplier (e.g. 0.3–1.7) and may get a **"character"**:
  rich in food but poor in tools, looted, untouched.
- The simplest effect and the most noticeable one.

### C. Shuffling positions in a scene
- **Decision (2026-12-19): random places, not just shuffling.** Items should land at random points on
  cabinets, tables, shelves and the floor, so that runs do not repeat.
- Method: a random point in the room, a ray down, then tests for flatness, free space and the
  player's reach. If no place is found, the item stays where it was.
- The percentage of moved items is set in the `.ini`. Keys and story items stay in place.
- Range: the same scene to begin with (proposal, not confirmed yet).
- **Works in game** (prototype). Items keep their new places after leaving the house and coming back
  (tested); saving to disk, quitting and loading again is not covered by a test yet.
- Choice of furniture (2026-12-19, tested in 4 houses): the room is surveyed first, then each item
  picks a piece of furniture, a shelf and a point, all equally likely. Touching segments of the same
  kind (a kitchen counter) are one piece; things lying on furniture count as that furniture.
- Open question: shuffle within a scene or across a whole region (interiors and the outdoors)?
- Findings and risks: `docs/RE-NOTES.md`, section "Item positions".

### D. Random container tables
- A container sometimes draws from a different table: a kitchen cupboard from the workshop table, a
  wardrobe from the first aid table etc.
- A random percentage of empty containers per region (linked with B).

### E. Rare items in random places
- Like RIRS, but at any loot position in the world instead of a list of hand-placed points.
- No guarantees: chances and limits come only from the `.ini`.

### F. Random start: **MAYBE LATER** (decision 2026-12-18: not implemented for now)
**Random starting place, as agreed on 2026-12-18:**
- **Point**: any point on the navmesh (no hand-made list). Only physically impossible points are
  rejected: in water, inside rock, under the map.
- **Regions**: only those vanilla offers as a start. The mod **always rolls** the region from that
  list itself, regardless of the choice in the menu.
- **Interiors**: the start may be in an interior (building, cave, mine), including places locked with
  a key or requiring a prybar. The chance of an interior is set in the `.ini`. Only interiors of
  vanilla starting regions.
- **Full chaos**: no filter for predators or distance from shelter, **no check whether there is a way
  out** (starting in a trap = new game).
- **Modes**: all sandboxes (including Custom). Wintermute and challenges are untouched.
- **Independent of the loot seed**: the starting place is rolled separately.
- **Unchanged**: starting gear, time of day, weather and character state as in vanilla. The idea of
  gear templates was rejected.
- To check technically: how to override the spawn (`ExperienceMode` / `SandboxConfig`, see
  TrespasserMod), picking a random point on the navmesh (`NavMesh.SamplePosition` for random
  coordinates within the terrain) and loading an interior scene instead of a region. CampOffice has
  no navmesh, so interiors need a different method.

### G. Run modifiers (as in a roguelike)
- At the start 1–3 modifiers are rolled, e.g. "long winter" (temperature drops faster), "hungry
  wolves", "dry lakes" (fewer fish), "burnt town", "generous beach".
- Shown to the player at the start, optionally hidden and discovered along the way.
- Some parameters can be changed through `ExperienceMode` (as in Trespasser).

### H. Random story finds
- "Traveller's stash": a bag of loot in a random place and a note hinting where it is.
- A reward for exploring instead of for knowing the map.

### I. Items "banned" on Interloper, with a small chance
- **Established from the code (2026-12-19)**: a ban is the `DisableObjectForXPMode` component on a
  prefab or object, checked in the world and in loot tables. Hook: `docs/RE-NOTES.md`.
- Items that Interloper normally does not spawn (e.g. firearms, some clothes and tools; the **exact
  list is to be determined** from game data) may appear with a **small chance** (e.g. 1–3% per run or
  per region by default, set in the `.ini`, 0 = off).
- Method: when rolling a replacement (C/E), with a small probability turn an ordinary item into a
  banned one or put it in a container.
- A limit for the whole run (e.g. at most 1 weapon), so that it is a jackpot and not the norm.
- **Decision (2026-12-18)**: **every weapon** (rifle, revolver, flare gun, bow etc.) and
  **ammunition** (as separate finds) may appear, with a **very, very small** chance. Fractions of a
  percent by default; the user sets exact values and limits in the `.ini`.
- The seed decides whether such a thing exists in a given run.

### J. House stories (idea, 2026-12-19, liked by the user)
- On the first visit a building rolls what happened to it: looted, untouched, someone's hideout (empty,
  with one hidden stash), warehouse (far too much of one thing), themed (hunter, doctor, mechanic),
  wrecked, total mess. Rolling every item separately makes all houses average; a story makes them differ.
- Stories also change the furniture: some pieces are missing, some are tipped over. Chances in the `.ini`.
- **Goal (user): the house should be unrecognisable**, without breaking the game. Method: keep walls, stairs
  and windows, furnish the rest from scratch. An experiment in 4 houses worked (`docs/RE-NOTES.md`).
- Works: on the first visit a building changes by itself, in the saves listed in `ChaosLoot.ini`; exits and
  passages stay free; stoves, sinks and baths stay in place; "Destroy (free)" as a way out.
- To solve: matching pieces stay together (chairs at a table), tall furniture not in front of windows.

### K. Less searching (the user's complaint: searching small containers is boring)
- Proposal: drawers, desks, dressers, night tables and kitchen cabinets are emptied into the room;
  safes, crates, lockers, fridges, first aid kits, luggage and corpses stay and become more varied.

---

## 5. Fairness and safety

- **Roll only once**: on the first visit to a scene, not when loading a save.
- **No softlocks**: items needed for progress (e.g. keys, story items) are excluded from the rolls.
- **No guaranteed spawns** (decision): every place that can be randomised is randomised. Vanilla's
  static certainties are rolled too. The only exceptions are story items and keys (see above).
- **Interloper bans**: respected by default (e.g. no firearms on Interloper), apart from the small
  chance from mechanic I; plus a "total chaos" option.
- **Existing saves**: the mod works only on new games, or only in scenes not visited yet (like
  Reduced Loot).
- **Compatibility with Trespasser**: Trespasser patches loot too (the same hooks). The patch order or
  common rules need to be agreed; best to test both mods together from the start.
- **ModComponent items** (item mods): do we randomise them as well?

---

## 6. Proposed order

0. **Skeleton**: done (project, `.ini` parser, log, repository).
1. **Random positions in a scene (C)**: prototype works, balancing in progress.
2. **Seed (A) + region wealth (B)**.
3. **Containers (D) + rare items (E) + banned Interloper items (I)**.
4. **Modifiers (G) + finds (H)**. Random starting place (F): maybe later, outside the plan.
5. Balancing, testing with Trespasser and TLDev, release on tldmods.net.

Every stage ends with an in-game test and a check of `Latest.log`.

---

## 7. Open questions

1. The final name of the mod ("Randomizer" is taken).
2. Which mechanics from section 4 go into the first version?
3. How much randomness by default: subtle (almost like vanilla) or strong?
4. Shuffling within a scene or across a whole region?
5. Run modifiers visible or hidden?
6. Entering a seed by hand (sharing runs)?
7. Integration with Trespasser: a separate mod or a shared library of loot hooks?
