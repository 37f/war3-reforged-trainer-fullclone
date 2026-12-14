[中文](README.md) | [English](README.en.md)

# Warcraft III Trainer · v2.2.9 FullClone R38

> **FullClone R38** integrates upstream v2.2.9 with the R37 workbench and Classic 1.29.2.9231 support. Reforged now checks the selection and ability level when replacing hero skills, ID catalogues show all matches, and Classic player labels use a middle dot. This updated R38 build also adds hold-to-drag Ctrl+X (including ground items), hold-left-click auto-repeat, full-map enemy weaken/kill/pull and ally empower (units and heroes only), and a fast-restock map copy generator for all shops across both editions. See the [R38 notes in Chinese](FULLCLONE_2.2.9_说明.md).

A Warcraft-style desktop interface for editing units, abilities, items, and resources, with batch editing. Save and restore equipment, talents, and items from 30-slot backpacks for one hero or all selected heroes. Loadouts can be imported and exported. Prepare map definitions, extract saves, search and export custom objects and upgrades, or embed classic HKE menus into map copies for independent in-game use.

## Download and run

Run `War3ReforgedTrainer-v2.2.9-FullClone-R38.exe`. Enter a map, select a unit and connect. See [FullClone releases](https://github.com/37f/war3-reforged-trainer-fullclone/releases) for published builds. The original author’s edition is available on the [website](https://twomengxi.xyz/trainer/?lang=en) and [upstream v2.2.9 release page](https://github.com/dc114154qq/war3-reforged-trainer/releases/tag/v2.2.9).

Windows 10/11 x64. No Python, Node.js or separate frontend server is needed. Startup offers Microsoft WebView2 setup when it is missing or outdated; installation requires Internet access.

For a blank or black window, run `.\War3ReforgedTrainer-v2.2.9-FullClone-R38.exe --safe-render` from its folder in PowerShell. Startup failures display a native error dialog with the log path. Logs normally live in `%LOCALAPPDATA%\War3Trainer\log\desktop-startup-*.log` and include the trainer version, EXE checksum, WebView2 version and interface errors. Attach the trainer operation log when a game action fails. A failed Alt+P request no longer blocks later presses; each new request reads the current target again. The hero skill catalog includes the Forsaken Paladin and its four abilities.

HKE injection preserves old map object definitions. An incomplete auxiliary object catalogue no longer blocks injection; details are recorded in the processing log.

ID search and custom map data can add items or abilities, create units, and set upgrades. Unit creation starts after a three-second countdown; move the cursor into the game view. Upgrade levels default to the catalogue maximum and remain editable.

Switching sections retains catalogue position, search, and filters. Global hotkey settings, common inputs, file paths, and chapter order are saved. Drag the top chapters to reorder them. Restore the default order from the system menu.

## Build from source

Use the `229` scripts below. The older `R38_使用说明.md` and `War3ReforgedTrainer-FullClone-R38.spec` files in the root belong to the v2.2.5 test build.

Windows x64, Python 3.12 and Node.js 22 or 24. The helper downloads and verifies pinned native components and Microsoft setup dependencies.

```powershell
python -m pip install -r requirements-build.txt
python tools/prepare_build_baseline_229.py
npm ci --prefix frontend
npm run build --prefix frontend
python tools/build_fullclone_release_229.py --bridge-image tools/war3_bridge_24268.dll
python tools/build_fullclone_release_229.py --verify-only
```

The build creates `dist-2.2.9-fullclone-r38-verified/<hash-prefix>/War3ReforgedTrainer-v2.2.9-FullClone-R38.exe`.

[R38 validation](docs/FULLCLONE_2.2.9_VALIDATION.json) · [Upstream validation](docs/VALIDATION.json)
