[中文](README.md) | [English](README.en.md)

# Warcraft III: Reforged Trainer FullClone

FullClone is an unofficial extension of the [original Warcraft III: Reforged Trainer](https://github.com/dc114154qq/war3-reforged-trainer).

## Current release · v2.2.9 FullClone R39

Based on FullClone R38, the original v2.2.9 trainer, and the R37 Workbench edition. Automatically detects Classic 1.29.2.9231 and Reforged 3.0+, retaining all four switchable layouts (Modern, Workbench, Classic Tabs, and 1.0.19).

- **`Ctrl+Z` Ability & Shop Cooldown Reset**: Pressing `Ctrl+Z` (or Reset Cooldowns) resets selected units' ability cooldowns and clears `stockStart` / `stockRegen` timers across selected, local, allied, and neutral-passive shops, refilling stock and refreshing the command card (also works with no unit selected, plus a dedicated Reset Shop Cooldowns button).
- **Free Shops (0-Cost Toggle & Exact Restore)**: Toggleable one-click button in Elephant → Battle Tools sets all items and hireable shop units/heroes to 0 gold and 0 lumber (leaving normal Barracks training costs untouched), and restores exact original prices on the second click; resets cleanly on map change or disconnect.
- **Cyclic Auto-Cast Timers & Berserk Empower**: Independent 2–300 s cyclic auto-cast checkboxes for **Weaken All Enemies** and **Empower Allies** (deferring during `Ctrl+X` drag and stopping on disconnect/map change); **Empower Allies** now also applies Orc Troll Berserker's **Berserk (`Bbsk`)** alongside Bloodlust, Roar, and Inner Fire (tech-free, zero-mana, non-interrupting self-cast that preserves native `Absk` on Troll Berserkers).
- **Classic 1.29 Smooth `Ctrl+X` Drag & Selected Ground Item Move**: Upgrades Classic 1.29 `Ctrl+X` drag with live `WorldFrame::RayFromUI` terrain raycasting, named-event immediate wakeup + 1 ms timer precision, 64-byte header-only fast drag loop, cliff/water pathing tolerance, and `CSelectionWar3` selected ground-item detection matching Reforged 3.0+.
- Retains all R38 features: smooth hold-to-drag `Ctrl+X` (including ground items), hold-left-click auto-repeat, full-map battle tools, fast-restock map copies, and all upstream v2.2.9 improvements.

- [Release and downloads](https://github.com/37f/war3-reforged-trainer-fullclone/releases/tag/v2.2.9-fullclone-r39)
- [Windows x64 executable](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.9-fullclone-r39/War3ReforgedTrainer-v2.2.9-FullClone-R39.exe) · [Complete source ZIP](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.9-fullclone-r39/War3ReforgedTrainer-v2.2.9-FullClone-R39-source.zip)
- [Browse source](source-v2.2.9/) · [Release notes in Chinese](releases/v2.2.9-R39/R39_CHANGELOG_ZH.md) · [SHA-256 checksums](releases/v2.2.9-R39/SHA256SUMS-R39.txt)

## Previous stable release · v2.2.9 FullClone R38

Based on the original v2.2.9 trainer and the FullClone R37 Workbench edition. Automatically detects Classic 1.29.2.9231 and Reforged 3.0+, retaining all four switchable layouts (Modern, Workbench, Classic Tabs, and 1.0.19).

- **Smooth Hold-to-Drag (`Ctrl+X`)**: Continuous cursor-following drag for units, buildings, and ground items. On Reforged 3.0+, supports both directly selected ground items (via `CSelectionWar3`) and cursor-hovered ground items with in-process sloped terrain raycasting and map-bounds clamping; stops cleanly on release, pickup, or selection/map change.
- **Hold Left-Click Repeat**: Opt-in auto-clicker (40–2000 ms interval) scoped strictly to the foreground game client window.
- **Full-Map Battle Tools**: Adds **Weaken All Enemies** (Cripple, Slow, Curse, Faerie Fire), **Empower All Allies** (Bloodlust, Roar, Inner Fire on self and mutual allies only), **Hold to Kill All Enemies**, and **Pull All Enemies**, with diplomacy filtering, fog retry, and building/neutral-passive exclusion.
- **All Shops Fast Restock**: Generates a non-destructive `-快速补货` map copy with 0s initial stock delay and 1s restock interval across all `war3map.w3t` / `war3map.w3u` shop records while preserving prices, stock max, and tech requirements.
- Incorporates upstream v2.2.9 hero skill replacement with rollback, full untruncated ID catalogues, Classic player names, and inline quest/map notices.

- [Release and downloads](https://github.com/37f/war3-reforged-trainer-fullclone/releases/tag/v2.2.9-fullclone-r38)
- [Windows x64 executable](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.9-fullclone-r38/War3ReforgedTrainer-v2.2.9-FullClone-R38.exe) · [Complete source ZIP](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.9-fullclone-r38/War3ReforgedTrainer-v2.2.9-FullClone-R38-source.zip)
- [Browse source](source-v2.2.9/) · [Release notes in Chinese](releases/v2.2.9-R38/R38_CHANGELOG_ZH.md) · [SHA-256 checksums](releases/v2.2.9-R38/SHA256SUMS-R38.txt)

## Previous stable release · v2.2.8 FullClone R37

Based on the original v2.2.8 trainer, this release detects Classic 1.29.2.9231 and Reforged 3.0+ automatically. Classic gains an opt-in Ctrl+Shift+K shortcut for killing selected units. Current-map and quest inspection, team monitor preferences, and the author's random equipment slot option are included.

The December 2, 2026 update adds quest-region camera navigation in Classic and fixes stock campaign detection, long-distance clone placement, and several spell shortcuts.

The December 10, 2026 update adds a fourth "Workbench" dark-sidebar interface (keeping all three existing layouts switchable without remounting) and fixes Classic 1.29 ID catalog search (restoring hero proper names, multi-level upgrade names, descriptions, categories, alias matching, and full listing beyond 200 entries).

- [Release and downloads](https://github.com/37f/war3-reforged-trainer-fullclone/releases/tag/v2.2.8-fullclone-r37)
- [Windows x64 executable](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.8-fullclone-r37/War3ReforgedTrainer-v2.2.8-FullClone-R37.exe) · [Complete source ZIP](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.8-fullclone-r37/War3ReforgedTrainer-v2.2.8-FullClone-R37-source.zip)
- [Browse source](source-v2.2.8/) · [Release notes in Chinese](releases/v2.2.8-R37/R37_CHANGELOG_ZH.md) · [SHA-256 checksums](releases/v2.2.8-R37/SHA256SUMS-R37.txt)

## Previous stable release · v2.2.6 FullClone R34

This release brings the R33 extensions to the original trainer’s v2.2.6. It includes the new 30-slot backpack loadouts, same-tier talent effect merging, saved hotkey preferences, and the existing FullClone gameplay, diplomacy, quest inspection, and layout features.

- [Release and downloads](https://github.com/37f/war3-reforged-trainer-fullclone/releases/tag/v2.2.6-fullclone-r34)
- [Windows x64 standalone executable](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.6-fullclone-r34/War3ReforgedTrainer-v2.2.6-FullClone-R34.exe)
- [Complete source ZIP](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.6-fullclone-r34/War3ReforgedTrainer-v2.2.6-FullClone-R34-source.zip) · [Browse source](source-v2.2.6/) · [SHA-256 checksums](releases/v2.2.6-FullClone/SHA256SUMS-R34.txt)

The build passed 396 automated tests and an offline check of the packaged desktop UI. Live game operations have yet to be verified for this release.

## Earlier prerelease · v2.2.7 FullClone R36-Test

This build incorporates the original trainer’s v2.2.7 fixes for resource locks, batch operation feedback, and save folder scanning. In the Elephant panel, Operation History shows the last 30 unit transfers and diplomacy template changes for the current map and lets you undo individual operations.

- [Prerelease and downloads](https://github.com/37f/war3-reforged-trainer-fullclone/releases/tag/v2.2.7-fullclone-r36-test)
- [Windows x64 standalone executable](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.7-fullclone-r36-test/War3ReforgedTrainer-v2.2.7-FullClone-R36-Test.exe)
- [Complete source ZIP](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.7-fullclone-r36-test/War3ReforgedTrainer-v2.2.7-FullClone-R36-Test-source.zip) · [Browse source](source-v2.2.7/) · [SHA-256 checksums](releases/v2.2.7-R36-Test/SHA256SUMS-R36-Test.txt)

The build passed 403 automated tests. All three layouts were tested with mock game data. Live game operations have yet to be verified. [Verification record](releases/v2.2.7-R36-Test/VERIFICATION.json)

## Previous release · v2.2.5 FullClone R33

- [Release and downloads](https://github.com/37f/war3-reforged-trainer-fullclone/releases/tag/v2.2.5-fullclone-r33)
- [Windows x64 standalone executable](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.5-fullclone-r33/War3ReforgedTrainer-v2.2.5-FullClone-R33.exe)
- [Complete source ZIP](https://github.com/37f/war3-reforged-trainer-fullclone/releases/download/v2.2.5-fullclone-r33/War3ReforgedTrainer-v2.2.5-FullClone-r33-source.zip) · [Browse source](source-v2.2.5/)
- [Cumulative changelog in Chinese](source-v2.2.5/R33_CHANGELOG_ZH.md) · [SHA-256 checksums](releases/v2.2.5-R33/SHA256SUMS-r33.txt)

R33 is the public release number. The Windows file version is `2.2.5.338`.

## R33 update · 2026-11-20

- Bulk alliance restoration processes all recorded players in one game call and keeps records for unverified slots.
- Neutral Hostile, Neutral Passive, and inactive slots can be dragged to diplomacy templates. Optional page memory has returned to Teams and Players.
- Hold a player card and use the mouse wheel to scroll the whole page before dropping it on another team.
- Restore the original owner of selected units or all recorded units. The transfer button and Ctrl+I+U share the records saved before each unit's first transfer in the current map session.

## Changes since the public R32 release

| Local build | Changes included in R33 |
| --- | --- |
| R33 | Moved to the original trainer's v2.2.5. Expanded static Lua quest analysis to recognize more standard callbacks, boolean conditions, and text wrappers. |
| R34 | Added army-wide health and mana refill and item ID filters for gathering ground items. |
| R35 | Added clone formations, army freeze and restore, three supply pack presets, and more spells that can be cast at the cursor. |
| R36 | Improved localized quest text and live state reporting for JASS quests with a unique match. Bound `Ctrl+Space` to army refill and `Ctrl+F2` to the selected cursor spell. |
| R37 | Kept known player names visible during transient read failures. Updated diplomacy cards, counts, and player details as soon as the game confirmed a drag-and-drop change. |
| R38 | Added a switch between in-game player names and map-defined names. Removed page memory from Teams and Players. Extended the English UI to the FullClone controls, hotkeys, player directory, and quest viewer. |

## Using the extensions

- The player directory shows teams, players, and diplomacy templates. Dragging a player to another template applies the corresponding alliance rules. The restore controls use the relationships saved before the first change in the current session.
- `Ctrl+Space` refills the selected unit owner's eligible army according to the panel's scope. `Ctrl+F2` casts the selected spell at the cursor. `Alt+F2` gathers matching ground items according to the item filter.
- The read-only quest viewer shows map-authored objectives, completion and failure conditions that can be resolved, and location links where available. Live status is available for uniquely matched JASS quests. Lua quest analysis is static.
- Choose **English** in **System → Interface language**. Map-authored text and player nicknames retain the language of the source data.

See the [supported game builds and usage limits](source-v2.2.5/R33_CHANGELOG_ZH.md#当前行为和使用范围). This update passed 395 automated tests with one upstream source comparison skipped. Browser tests exercised wheel scrolling, diplomacy, page memory, and the ownership controls in all three layouts with fixture data. Live game writes were outside this verification run. [Verification record](releases/v2.2.5-R33/R33_VERIFICATION.json)

## Older releases

[Reforged release archive](https://github.com/37f/war3-reforged-trainer-fullclone/releases) · [Earlier version notes in Chinese](README.md#以往版本说明) · [Separate Warcraft III Legacy project](https://github.com/37f/war3-legacy-trainer)
