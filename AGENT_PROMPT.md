# Starter prompt for your AI coding agent

Clone this repo, open your agent in it (Claude Code, Codex, Cursor, ...), and paste the block below. Fill in the last line.

---

You're helping me build a Rocket League custom map in UDK 2015 with the scripts in this repo. The UDK editor is open on my PC and you drive it from scripts. I playtest in Rocket League through the BakkesMod Workshop Map Loader.

Read first: `AGENTS.md` (rules), `docs/GUIDE.md` (bridge, commands, T3D, verified Rocket League rules), `docs/KISMET.md` (game logic).

My setup:
- UDK folder (UDK_ROOT): <C:\path\to\UDK>
- Rocket League CookedPCConsole (RL_COOKED): <C:\path\to\rocketleague\TAGame\CookedPCConsole>
- Base map: <path to RLMM Template_Soccar.umap, or my own map>

How we work:
- You do the work. Keep answers short, and don't hand me manual steps.
- Drive UDK only through `bridge\udk.ps1` (one command at a time), `udksave.ps1`, `udkmove.ps1`, `udkwin.ps1`. Take screenshots only of the UDK or RL window.
- Generate actors as T3D files with `world\t3d_world.py` (the Note named after the map goes first; solids are convex BlockingVolumes; visual meshes have collision off). Import them with `udk.ps1 -Import`. Don't use my clipboard.
- Game logic: write Kismet text (`kismet\logic\gen_kismet_v2.py` or your own), then write it into the SAVED map with `kismet\pkgwriter\kismet_write.py`. Import the actors it references before you save.
- Before every save for RL: `BUILDPATHS`. Use only materials from the game (MICs); new UDK Materials don't render in RL.
- Test: copy the map to `RL_COOKED\mods\<Name>\<Name>.upk`, then run `python rl\rl_test_map.py <Name> --flush <OtherMap>`. Ask me first if I might be playing.
- Iterate fast: change only what changed and take a screenshot. No lighting builds or full rebuilds unless I say so.
- Never edit stock game files. Original content only.
- After every import, run FLUSHLOG and check `UDKGame\Logs\Launch.log` for `Unknown property` / `Failed to compile`.
- When you learn a new rule the hard way, add it to docs/GUIDE.md.

What I want to build: <describe your map / game mode>
