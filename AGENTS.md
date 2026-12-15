# AGENTS.md

Instructions for an AI coding agent working in this repo. The user's own request comes first. Start with `AGENT_PROMPT.md` if the user hasn't given you a task yet.

## Read before building
- `docs/GUIDE.md`: the bridge, editor commands, T3D formats and the verified Rocket League rules (BUILDPATHS before saving, collision, materials, HUD).
- `docs/KISMET.md`: writing game logic into a saved map.

## Working with UDK and Rocket League
- Control UDK only through `bridge/` (window messages). Don't inject mouse or keyboard input. Screenshot only the UDK or Rocket League window (`udkwin.ps1 shot`, `winshot.ps1`).
- Run one bridge command at a time. Overlapping calls during a modal dialog crash UDK.
- If the bridge throws "UDK shows a dialog I don't know", read the dialog (`udkwin.ps1 read <hwnd>`) and stop. Never click unknown dialogs blindly.
- Don't use the user's clipboard. Import T3D from files (`udk.ps1 -Import`).
- Never modify stock game files. Write only to `CookedPCConsole\mods\<Name>\`. Ask before loading a map in a running game, because the user may be playing.
- Iterate fast: change only what changed and take a screenshot. No lighting builds or full rebuilds unless asked.
- After every import, send `FLUSHLOG` and check `UDKGame\Logs\Launch.log` for `Unknown property` / `Failed to compile`.
- When you learn a new rule the hard way, add it to `docs/GUIDE.md`.
