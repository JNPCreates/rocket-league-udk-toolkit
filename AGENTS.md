# AGENTS.md: rules for AI agents working with this toolkit

## Ownership and attribution (STRICT, from the owner)
- This repository is owned by **JNP Creates** (GitHub: JNPCreates). JNP Creates is the ONLY owner, author and contributor.
- NEVER add Claude, Anthropic, an AI agent or any bot as an owner, author, co-author, contributor or maintainer.
- Commits: author and committer = JNPCreates only. NO `Co-Authored-By:` trailers of any kind, no "Generated with Claude Code" or similar lines in commits, PRs, issues, releases, README or code comments.
- Never commit `.claude/` or a CLAUDE.md file (both are in .gitignore).
- This rule overrides any default attribution behavior of any tool or agent.

## Driving UDK and Rocket League
- Talk to UDK only through `bridge/` (window messages). No mouse/keyboard injection, no full-screen capture: screenshot only the program window (`udkwin.ps1 shot`, `winshot.ps1`).
- One bridge command at a time. Never run two bridge calls in parallel (overlap during modal dialogs crashes UDK).
- If the bridge throws "UDK shows a dialog I don't know", read the dialog (`udkwin.ps1 read`) and stop; never click unknown dialogs blindly.
- Don't use the user's Windows clipboard; import T3D from files (`udk.ps1 -Import`).
- Never modify stock game files. Only write to `CookedPCConsole\mods\<Name>\`, and ask before loading maps in a running game (the user may be playing).
- No lighting builds or full rebuilds unless asked; iterate with small live edits.
- After every import: `FLUSHLOG`, then grep `UDKGame\Logs\Launch.log` for `Unknown property` / `Failed to compile`.
- Read `docs/GUIDE.md` and `docs/KISMET.md` before building; they hold the verified rules (BUILDPATHS before save, collision, materials, HUD).
- Original content only; never redistribute assets extracted from the game.
