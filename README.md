# Rocket League UDK Toolkit

Let your AI coding agent do the heavy lifting on Rocket League custom maps. This repo gives the agent full control of the UDK 2015 editor: it places the world, writes the game logic (Kismet), saves the map, and loads it in Rocket League to test it. You describe the map and playtest it.

**Quick start:** clone this repo, open your agent in it (Claude Code, Codex, Cursor, ...), paste [AGENT_PROMPT.md](AGENT_PROMPT.md), and describe the map you want.

No manual placing, no Ctrl+V pasting, no clicking through Kismet. The scripts also work by hand from PowerShell/Python.

## What it does

| Step | Tool | How |
|---|---|---|
| Send any editor command | `bridge/udk.ps1` | Types into UDK's command box using window messages. No mouse, no keyboard, no clipboard. Waits for idle and handles known pop-ups. |
| Place actors / build a level | `bridge/udk.ps1 -Import file.t3d` | `MAP IMPORTADD` of a generated T3D file |
| Move one actor quickly | `bridge/udkmove.ps1` | Takes about 10 s and keeps the actor's name |
| Save the map | `bridge/udksave.ps1 -Path X.udk [-Quiet]` | Uses the editor's own File > Save As (UDK has no silent map-save command). `-Quiet` (experimental) moves the dialog off-screen. |
| Inspect, click or screenshot editor windows | `bridge/udkwin.ps1` | `list`, `read`, `click`, `shot` |
| **Write Kismet with no GUI** | `kismet/pkgwriter/kismet_write.py` | Writes Kismet sequence objects straight into a saved `.udk`. Verified in UDK and in Rocket League. |
| Generate game logic | `kismet/logic/gen_kismet_v2.py` | JSON course in, Kismet out: ordered rings, checkpoints, respawn, reset button, timer and HUD |
| Read Kismet back out | `kismet/logic/kismet_dump.py` | Dumps a map's Kismet so you can check what was written |
| Generate world T3D | `world/t3d_world.py` | Convex BlockingVolumes (checked), collision-off meshes, an import file that starts with the Note named after the map |
| Test in game | `rl/rl_test_map.py` | Loads the map through BakkesMod RCON and reads RL's log: PASS/FAIL |
| Record the car's path | `rl/rl_record_fast.py` | Car position about 10 times a second over RCON, saved as CSV (finds teleports and bounces) |
| Screenshot Rocket League | `bridge/winshot.ps1` | Captures that one window, not the whole screen |

## Requirements

- Windows, PowerShell 5.1+, Python 3.10+
- UDK 2015 set up for Rocket League mapmaking (the RLMM setup with the dummy TAGame classes)
- For in-game testing: Rocket League launched **without anti-cheat** + BakkesMod with the Workshop Map Loader and RCON enabled. `pip install websockets`
- Recommended: the RLMM `Template_Soccar` map as a base (working collision, spawns, pylon, goals)

## Setup

1. Clone this anywhere. Set `UDK_ROOT` to your UDK folder, or put the repo inside it; the Kismet writer looks upward for `UDKGame`.
2. Set `RL_COOKED` to your `rocketleague\TAGame\CookedPCConsole` folder (used by the in-game test).
3. Start the UDK editor yourself. The bridge talks to the running editor.

```powershell
$env:UDK_ROOT  = 'C:\UDK\RocketLeague'
$env:RL_COOKED = 'C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole'
.\bridge\udk.ps1 'ACTOR SELECT NONE'          # bridge check: prints "Done: ACTOR SELECT NONE"
```

## The loop: build, logic, save, play

```powershell
# 1. open a base map and save it under your map's name (UDK's New Level dialog can't be scripted)
.\bridge\udk.ps1 'MAP LOAD FILE="C:\UDK\...\Maps\Templates\Template_Soccar.umap"'
.\bridge\udksave.ps1 -Path C:\UDK\...\Maps\MyMap\MyMap.udk

# 2. generate your world and logic actors as T3D, then import them
#    (the FIRST actor in the file must be a Note named exactly like the map package; see docs/GUIDE.md)
.\bridge\udk.ps1 -Import C:\work\mymap_world.t3d

# 3. build paths (required for Rocket League), then save
.\bridge\udk.ps1 'BUILDPATHS'
.\bridge\udksave.ps1 -Path C:\UDK\...\Maps\MyMap\MyMap.udk

# 4. write the game logic into the saved file
python -I kismet\logic\gen_kismet_v2.py examples\ring_course\example_course_v2.json --out C:\work\course
python -I kismet\pkgwriter\kismet_write.py C:\UDK\...\MyMap.udk C:\work\course_kismet.t3d C:\work\MyMap.udk

# 5. copy to the mods folder and test in game
Copy-Item C:\work\MyMap.udk "$env:RL_COOKED\mods\MyMap\MyMap.upk"
python rl\rl_test_map.py MyMap
```

Import the actors that the Kismet refers to (`course_actors.t3d`: trigger volumes, respawn markers) before you save in step 3. The writer resolves actor names from the saved map.

## Docs

- [docs/GUIDE.md](docs/GUIDE.md): how the bridge works, editor commands, T3D formats, and the hard-won gotchas (collision, materials, HUD, crashes)
- [docs/KISMET.md](docs/KISMET.md): the Kismet text format, port tables, and patterns that work in Rocket League
- [AGENTS.md](AGENTS.md): rules for AI agents that drive this toolkit

## Rules of thumb

- Run one bridge command at a time. Overlapping commands during a modal dialog crash UDK.
- Never edit stock game files. Test maps go only in `CookedPCConsole\mods\<Name>\<Name>.upk`.
- Only ship your own assets. Don't redistribute anything extracted from the game.

## License

MIT. See [LICENSE](LICENSE). Copyright (c) 2026 JNP Creates.

## Credits

- Rocket League mapmaking setup, UDK template and docs: [RocketLeagueMapmaking](https://github.com/RocketLeagueMapmaking)
- In-game map loading and RCON: [BakkesMod](https://bakkesmod.com)
