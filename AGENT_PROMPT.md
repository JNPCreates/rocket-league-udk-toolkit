# Starter prompt for your AI coding agent

Clone this repo, open your agent in it (Claude Code, Codex, Cursor, ...), and paste the block below. Fill in the last line.

---

You're helping me build a Rocket League custom map in UDK 2015 with the scripts in this repo. The UDK editor is open on my PC and you drive it from scripts. I playtest in Rocket League through the BakkesMod Workshop Map Loader.

Read `AGENTS.md` first. It tells you how to work here and which docs to read.

Set up first (do it yourself and only ask me if you get stuck):
- Find my UDK 2015 folder (the one with `Binaries\Win64\UDK.exe` and `UDKGame`) and my Rocket League `TAGame\CookedPCConsole` folder (Epic or Steam install). Set `UDK_ROOT` and `RL_COOKED` for your shell.
- Run `pip install websockets` (for BakkesMod RCON).
- If UDK isn't running, start it: `Binaries\Win64\UDK.exe editor` (working directory `Binaries\Win64`). Wait until `bridge\udk.ps1 'ACTOR SELECT NONE'` answers "Done".
- Find the RLMM `Template_Soccar` map in `UDKGame\Content` to use as a base, unless I give you a different map.

Then:
- If this map has no project folder yet, create one: `python -I tools\new_project.py <MapName>`. Fill in `PROJECT.md` and `DESIGN.md` with me. If it already has one, read its `STATUS.md` first.
- Follow `AGENTS.md` for everything else (workflow, verification levels, safety, when to ask me).
- Keep your messages to me short.

What I want to build: <describe your map / game mode>
