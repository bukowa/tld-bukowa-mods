# Findings from the game's code (TLD 2.61)

Source: pseudocode from `tldre` (`_re/minimal.sqlite`), read on 2026-12-19.
Method and field names are exact; addresses apply to this game version only.

## Run seed (mechanic A)

- The game already has its own run seed: `SceneTransitionData.m_GameRandomSeed`
  (`GameManager.m_SceneTransitionData`, a static field).
- It is rolled once for a new game in `GameManager.LaunchSandbox`
  (`Random.Range(int.MinValue, int.MaxValue)`) and stored in the save
  (`GameManager.Deserialize` reads it).
- `GameManager.GetRandomSeed(int seed)`:
  - outdoors: `m_GameRandomSeed ^ seed`;
  - indoors: `hash(m_PosBeforeInteriorLoad) ^ m_GameRandomSeed ^ seed`, so the same interior
    gives different loot depending on the region it was entered from.
- All loot rolls call `Random.InitState(GetRandomSeed(hash(object position)))` and then restore the
  `Random` state: `Container.PopulateWithRandomGear`, `Container.InstantiateContents`,
  `GameManager.RollSpawnChance`, `RandomSpawnObject.ActivateRandomObject`,
  `RadialObjectSpawner.Start`, `GearItem.RollSeededGearConditionAndWeight`,
  `GenericLiquidContainer.RollLiquidVolume`.
  Position hash: `(z >> 2) ^ (y << 2) ^ x` on the float bits.
- **Conclusion**: a separate seed file is not needed. Our seed can be derived from
  `m_GameRandomSeed`, and per-object rolls from `GetRandomSeed(position hash)`, as the game does.
  This gives determinism and resistance to reloading for free.

## Containers (mechanics D, E, I)

Life cycle:
1. `Container.Start` → `PopulateWithScriptedGear` → `PopulateWithRandomGear` →
   `UpdateActiveMeshFromTotalWeight`. `Start` is guarded by `m_StartHasBeenCalled`.
2. `PopulateWithRandomGear` writes prefab **names**, not objects, to
   `m_GearToInstantiate` (`List<string>`).
3. Save: `Serialize` stores `m_NotPopulated`, `m_RolledSpawnChance`, `m_Inspected` and
   `m_GearToInstantiate`. On load, `Deserialize` overwrites the list from the save, so reloading
   does not reroll.
4. On opening: `ShowContainerContents` → `InstantiateContents` creates items from the names
   (also seeded by position).

`PopulateWithRandomGear` step by step:
- `chanceEmpty = m_ChanceEmpty`, table `m_LootTableData`;
- item count reduction: `ExperienceModeManager.GetReduceMaxItemsInContainer()`; in Custom mode also
  `m_MaxItemReductionByEmptyContainerChance` and a `Random.value` roll;
- if the reduction leaves 0 items: `chanceEmpty = max(m_ChanceEmpty,
  ExperienceMode.m_ChanceForEmptyContainer)` and the count returns to `m_MaxRandomItems`;
- seed: `Random.InitState(GameManager.GetRandomSeed(hash(position)))`;
- `Random.Range(0, 100) < chanceEmpty` → empty container (done);
- count: `Random.Range(m_MinRandomItems, max + 1)`;
- locked container or safe (`Lock.RollLockedState`, `IsLocked`/`IsSafeLocked`): table
  `m_LockedLootTableData` and `m_Min/MaxRandomItemsLocked`;
- `m_LootTable.DrawRandomPrefabs(n, list)` (virtual, from `RandomTableData<T>`), then missing
  items are drawn with `DrawRandomPrefab()`;
- the names end up in `m_GearToInstantiate`.

**Hook**: Postfix on `Container.PopulateWithRandomGear` (replace, add or remove names in
`m_GearToInstantiate`). It runs on the first visit and the save makes the result permanent.
To check: `PopulateWithScriptedGear` (`m_ScriptedItemPrefabs` + `m_ScriptedItemFilter:
GameModeFilter[]`), the fixed, "guaranteed" container contents.

## Loose items in the world: guaranteed spawns

`GearItem.RollSpawnChance`:
- rolls only if the item has never been in the inventory or a container and has not rolled yet
  (`m_RolledSpawnChance`);
- **`m_SpawnChance == 100` → never rolls**, the item is always there
  (these are the "guaranteed spawns" to remove);
- otherwise `GameManager.RollSpawnChance(go, m_SpawnChance *
  ExperienceModeManager.GetGearSpawnChanceScale())`: seeded by position, `Utils.RollChance`,
  `SetActive(false)` on failure.

**Hook: Prefix on `GearItem.ManualStart`** (change `m_SpawnChance` before the roll).
Do not hook `GearItem.RollSpawnChance`: the database has no calls to it because its body is inlined
in `ManualStart`, so the hook might never fire.
`ManualStart` is called by `GearItem.ManualUpdate` and `GearItem.Deserialize`, so check
`m_RolledSpawnChance`, `m_BeenInPlayerInventory` and `m_BeenInContainer`.
Exceptions: keys and story items (`m_MissionObject`, `m_NarrativeCollectibleItem`).

## Mode bans (Interloper etc., mechanic I)

- `ExperienceMode` has **no** list of banned items, only multipliers: `m_GearSpawnChanceScale`,
  `m_ReduceMaxItemsInContainer`, `m_ChanceForEmptyContainer`, `m_BaseResourceAvailability`,
  `m_DecayScale`.
- A ban is a component on a prefab or object:
  - `DisableObjectForXPMode` with `m_XPModesToDisable: List<ExperienceModeType>`;
  - `EnableObjectForXPMode` with `m_XPModesToEnable`;
  - the similar `DisableObjectForGameMode` and `EnableObjectForGameMode` (`GameModeFilter`);
  - common interface: `TLD.Gameplay.IShouldDisableForCurrentMode`.
- Custom mode: `ExperienceModeManager.GetCustomLootXPType()` (the "loot as in ..." setting) is used
  instead of the mode type.
- Where a ban applies:
  - world objects: `DisableObjectForXPMode.Update` → `ShouldDisableForCurrentMode()` →
    `SetActive(false)`;
  - loot tables: `LootTableData.ShouldFilterOutPrefab` → `ShouldDisableForCurrentMode(prefab)`
    (`IShouldDisableForCurrentMode` components on the prefab) and `LootTable.DisableForXPMode`.
- **Hook**: Postfix on `DisableObjectForXPMode.ShouldDisableForCurrentMode` and
  `LootTableData.ShouldDisableForCurrentMode`. Return `false` with a very small, deterministic
  chance (seed + position or name).

`ExperienceModeType`: Pilgrim, Voyageur, Stalker, Story, ChallengeRescue, ChallengeHunted,
ChallengeWhiteout, ChallengeNomad, ChallengeHuntedPart2, Interloper, Custom, …

## Random spawners

- `RandomSpawnObject`: `m_ObjectList` + `m_Weights`; how many to enable depends on the resource
  level: `GetNumObjectsToEnableCurrentXPMode()` = `m_NumObjectsToEnableByLevel[
  XPMode.m_BaseResourceAvailability]` (default index 2). There are also
  `m_NumObjectsToEnablePilgrim/Voyageur/Stalker/Interloper` fields (probably obsolete, to check).
  The `m_Disablers` list holds mode bans for the objects.
  Called from: `Initialize`, `MaybeReroll` (`m_RerollAfterGameHours`), `CheckForSpawnInOldSaves`.
- `RadialObjectSpawner.Start`: sticks, stones, plants; seeded as above.

## Item positions (mechanic C)

- Loose items: the game only rolls "present or absent". That they stand at hand-placed points in
  the scene is inferred from the code; we have not looked at the scene files.
- `RandomSpawnObject` enables (`SetActive`) objects from its list, it does not move them.
- `RadialObjectSpawner` picks a random position within a radius (`m_MinRadius`..`m_MaxRadius`).
- Save: `GearItemSaveDataProxy` has `m_Position` and `m_Rotation`.
- Placement by the player (`PlayerManager`): `DoPositionCheck`, `GetLayerMaskForPlacementPosition`
  (returns `0x101c0b41`), `get_FloorPlacementNormalThreshold`,
  `CheckBoundsAgainstObjectsThatBlockPlacement`, `CheckBoundsAgainstBlockPlacementColliders`,
  `GetGearPlacePoint`.

### Random surfaces: what the code says (2026-12-19)

- **The save keeps the new place**: `GearItem.Serialize` stores the current position and rotation.
  `SaveGameSystem.LoadSceneData` calls `GearManager.DeleteAllActive`, then
  `GearManager.Deserialize` recreates items from the save at the stored positions.
  The position fix-up on load applies only to item save versions < 5.
- **Built-in placement**: `GearItem.StickToGroundAndOrientOnSlope(ref pos, navMeshCheck,
  verticalOffset, ignoreCorpseLayer)`: ray down, placement at the hit point and rotation to the
  slope. The game uses it when dropping items and in `DropAndScatterItems`.
  - `navMeshCheck == 0` requires a point close to the navmesh, which must be bypassed for shelves.
  - It does not check flatness or free space itself: we do that.
  - Ray mask: `0x180c1b41`, plus `0x100000` when corpses are not ignored.
- **Free space**: `AiUtils.PositionIsClearGivenCollisionMask(go, radius, pos, ignoreSelf, mask)`
  (used by `RadialObjectSpawner`). Note: it modifies the `pos` passed in.
- `PlayerManager.DoPositionCheck` is not usable: it depends heavily on the camera and the player's
  placement mode.
- Item condition (`RollSeededGearConditionAndWeight`) is rolled in `Awake`, before any move.
- The chance roll in `ManualStart` uses the position as a seed, so move items after it (Postfix).
- `GearItem.InstantiateAndDeserializeGearItem` calls `DisableObjectForXPMode.RemoveDisabler`: an item
  that has been saved once will not disappear on load because of a mode ban (good for mechanic I).

**Checked in game on 2026-12-19**: CampOffice has no navmesh (`NavMesh.SamplePosition` always fails),
so the player's reach is checked with our own raycasts (`mods/ChaosLoot/src/Space3D.cs`).

### In-game test: CampOffice, 26 scatters of 53 items (2026-12-19)

- 1340 of 1378 moved (97%), about 0.1 s per scatter. 58% on furniture, 42% on the floor.
- Everything stayed within the bounds in which the original items stood.
- Problem: counters take 84% of the furniture spots, mostly the lower shelf (0.4 m). Counters are
  built from many separate segments. Solved by `FurnitureMap.cs`: in the tests no piece
  gets more than 10% of the items on furniture.
- The upper floor empties only when F9 is pressed repeatedly (12 items after the first press, 0 after
  a dozen), because each scatter starts from already moved places. After the first press it is as in
  the original. The finished mod scatters once, so this is an artefact of the test, not a bug.
- Mostly large things do not fit: PaperStack, BedRoll.
- The log does not show how it looks, whether items can be picked up, or whether they stay after
  coming back: the player has to judge that.

### Facts found by the feature tests (2026-12-19)

- Invisible colliders of gear items are often bigger than the visible model (easier to click), so use the
  renderer bounds to judge whether something is stuck.
- The game pauses when its window loses focus (`GameManager.m_PausedWhenFocusLost`).
- The game runs normally on a separate, hidden Windows desktop (`tools/game/HiddenDesktop.cs`).

### Changing the furniture (experiment in 4 houses, 2026-12-19)

- Furniture objects (`OBJ_*`, `CONTAINER_*`, `INTERACTIVE_*`) per house: 120-470, of which 6-24 have a
  `Container` and 61-331 a `BreakDown`. None is static-batched: each can be hidden, moved and rotated.
- Things standing on removed furniture stay in the air: whatever stands on a piece must go with it or fall.
- Lamps and wall decorations must not be tipped over like chairs.
- **The game saves the new layout itself.** Movable furniture is a `DecorationItem` with a `Placeable`
  (guid, position, rotation, scale, active), kept by `TLD.Placement.PlaceableManager`
  (`SerializeScenePlacements`). Plain transform changes and `SetActive(false)` are enough: after leaving
  and coming back, and after saving to disk and restarting the game, everything is where it was left.
  Exception in the game itself: `OBJ_PictureFrameH2_Prefab` in FarmHouseA is set to height 0.44 on every load.
- **Room culling**: `BoxSectorManager` disables the renderers of rooms the player cannot see. A disabled
  renderer does not mean the piece is unused. A `DecorationItem` belongs to the room its middle is in
  (`MaybeAddDecorationIntoSystem`, `DecorationItem.ReassignBoxSectors`), so a moved piece can vanish.
- The player's `CharacterController`: radius 0.3 m, height 1.77 m, step 0.05 m, skin 0.08 m.
- **First visit to a scene**: `SaveGameSystem.m_DidSceneRestore` is false after loading when the save has no
  data for the scene (`SlotData.m_Dict` has no key with the scene's name).
- `DecorationItem.DecorationParent/DecorationChildren` say what stands on what.
- Refurnishing a house (take out, then place biggest first, the same side to a new wall): 27-48 pieces per
  house, 158 of 162 found room, under 0.1 s. Walkable floor spots dropped by 2-12%; doors and rooms stay
  reachable (`furnish.feature`).

## Containers: search time

- `ContainerInteraction.PerformHold` sets `HoldTime` from two values of the container panel (not searched
  yet / already searched), so a Postfix should be able to shorten it per container. Not tried in game.

## Saves

- Folder: `%LOCALAPPDATA%\Hinterland\TheLongDark\Survival`, one `sandboxN` file per run.
  Having many runs at once is normal. Steam Auto-Cloud is in use.
- Death: `GameManager.HandlePlayerDeath` → `SaveGameSystem.DeleteSaveFilesForGameId` deletes all slots
  with the same `m_GameId`. A copy under a different number has the same `m_GameId`, so it would
  disappear together with the original. Keep backups outside the game folder.

## Game launch options

- `tld.exe -savefile=sandboxN`: no disclaimers, movie or menu, loads the slot directly
  (`EmptyScene.Start/Update` → `LoadPendingSave`). If the slot does not exist: the normal menu.
- `tld.exe -skipintro`: no disclaimers or movie, then the menu (`Panel_Boot.Enable`).
- **`-savefile` destroys the profile.** The save is restored before `profile_survival.<changelist>` has been
  loaded; restoring feats calls `SaveProfile`, which writes a nearly empty profile over the real one
  (achievements, statistics, run history, unlocked regions). Steam Cloud then uploads it. Use the option
  only through `run-tests.bat` and `test-game.bat`, which put the files back when the game closes.
- `-screen-width/-height` are written into the saved settings (`ApplyCommandLineParameters`):
  `%LOCALAPPDATA%\Hinterland\TheLongDarkNoSync\Survival\settings_survival.<changelist>`.

## To check next

- `PopulateWithScriptedGear` and the `GameModeFilter` filter.
- `RandomTableData<T>.DrawRandomPrefab(s)`: weights and filtering.
