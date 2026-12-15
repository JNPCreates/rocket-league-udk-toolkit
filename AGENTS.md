# AGENTS.md

How an AI coding agent works in this repo. This file is the authority on agent behavior. Other docs hold technical facts (`docs/`), onboarding (`AGENT_PROMPT.md`) and the human introduction (`README.md`). The user's own instructions come first.

## 1. Project overview
This toolkit lets an agent build Rocket League custom maps in UDK 2015 end to end:
- generate the world as T3D text and import it into the running editor;
- write game logic (Kismet) straight into the saved map;
- save the map, copy it to the game's `mods` folder, and test it in Rocket League through BakkesMod.

The user describes the map and playtests it. You do the building, checking and fixing.

## 2. Agent responsibilities
- Work on your own toward the requested result. Make routine implementation decisions without asking.
- When something fails, find the cause before changing things. Fix it and check again.
- Keep going until the feature is implemented **and verified** (section 15), or until you're blocked.
- Ask only when a decision materially changes what the user gets (layout, game rules, art direction), or before anything in section 13 that needs permission.

## 3. Repository structure
| Path | Purpose |
|---|---|
| `bridge/udk.ps1` | Send editor commands, import T3D files, run command lists. Handles known pop-ups. Checks the log after every `-Import`. |
| `bridge/lock.ps1` | Cross-process lock used by every bridge script: parallel calls queue up instead of crashing UDK |
| `bridge/session.ps1` | Reserves the editor for a whole sequence (load, import, save) so no other agent changes the open map in between |
| `bridge/udksave.ps1` | Save the open map (File > Save As through window messages; `-Quiet` is experimental) |
| `bridge/udkmove.ps1` | Move, rotate or scale one actor (saves and restores the clipboard) |
| `bridge/udkwin.ps1` | List, read and click UDK windows; `shot` = screenshot of the editor |
| `bridge/winshot.ps1` | Screenshot of the Rocket League window |
| `world/t3d_world.py` | Writes T3D: convex BlockingVolumes, meshes with collision off, an import file that starts with a Note named after the map |
| `kismet/pkgwriter/kismet_write.py` | Writes Kismet text into a saved `.udk` |
| `kismet/logic/gen_kismet_v2.py` | Ring and checkpoint course logic: order, respawn, reset button, timer and HUD |
| `kismet/logic/kismet_dump.py` | Reads a map's Kismet back out |
| `rl/rl_test_map.py`, `rl/rl_rcon.py`, `rl/rl_record_fast.py` | Load a map in game, send RCON commands, record the car's path |
| `tools/new_project.py` | Creates `projects/<Map>/` from the template |
| `tools/verify_map.py` | Checks a saved map file (level 4): not empty, expected actors, Kismet, navigation |
| `tools/deploy_map.py` | Copies a map to `mods\<Map>\` only, refuses broken files, backs up first, keeps versioned builds; `--mark-good`, `--rollback` |
| `tests/` | Regression tests for the safety checks: `python -m unittest discover -s tests` |
| `projects/<Map>/` | One folder per map: PROJECT, DESIGN, STATUS, TESTING docs, config, generators, builds (section 14) |
| `examples/` | Minimal Kismet example; a sample ring-course config |
| `docs/GUIDE.md`, `docs/KISMET.md` | The technical reference: verified rules and formats |

## 4. Required documentation
If the map already has a folder, read `projects/<Map>/STATUS.md`, `DESIGN.md` and `PROJECT.md` first. Before your first build, read `docs/GUIDE.md`. Before writing game logic, read `docs/KISMET.md`. They hold the rules that cost hours to find, such as: BUILDPATHS before saving, how collision works in RL, that RL can't render new UDK Materials, the HUD text pattern, and the editor crash list. Don't re-derive what they already settle.

## 5. Development principles
- **Generate, don't hand-place.** The map comes from a generator script plus data files (JSON) in the user's project. Re-running the generator rebuilds the map. Never leave important state only inside the editor.
- **Small, fast steps.** Change only what changed: import or move just those actors, then check.
- **Lighting builds** (`BUILDLIGHTING`): only when the user asks. **Full rebuilds** (the whole build into a fresh map): only when an in-game test needs one or after a crash. Say so first if it will take more than about a minute.
- **One source of truth.** Positions, sizes and names live in the data file. The T3D, the Kismet and the collision are all derived from it, so they can't drift apart.
- **Readable generators.** Use clear names, constants for sizes in Unreal units (uu), and a short docstring with usage. Give actors stable names with a map prefix (`MM_Ring_012`), so Kismet and later edits can find them.
- **No clipboard.** The user may be working on the same PC. The one exception is `udkmove.ps1`, which saves and restores the clipboard; use it only if the user allows it. Otherwise change the generator and re-import the actor.

## 6. Implementation workflow
1. Understand the requested change and what "working" means for it. Read the project's `STATUS.md`.
2. Inspect the current generator, data and map (dump the Kismet or read the T3D if needed).
3. List the affected files, actors, volumes and logic.
4. Implement the change in the generator or data.
5. Import only the affected actors (T3D). Logic changes go through the Kismet writer on the saved map (section 10); T3D imports can't carry Kismet.
6. Read the log check that `udk.ps1 -Import` prints (`Unknown property`, `Failed to compile`, `Failed to find object`...). For other commands, run `FLUSHLOG` and read `Launch.log` yourself.
7. Take screenshots of the change (use the camera marker trick in GUIDE section 4) and **look at them**.
8. Compare the result with the request: position, scale, alignment, colour, logic.
9. Fix differences and repeat from step 4.
10. Update `projects/<Map>/STATUS.md`, then report what was done, the verification level reached and what is still open (section 16).

## 7. Map design standards
- **Scale:** design around the car and ball. Approximate sizes: car hitbox about 120 x 85 x 36 uu (Octane); ball radius about 93 uu; max car speed 2300 uu/s. The standard soccar field is about 8192 x 10240 uu with walls about 2044 uu high. Openings, ramps and rings must fit a car at speed with margin.
- **Readability:** the player must see where to go. Use clear landmarks, a consistent colour language (for example, one colour per section) and no visual clutter on the driving line.
- **Consistency:** one art direction per map. Reuse a small set of props and materials instead of many one-offs.
- **Original work:** genre-inspired modes are fine. Don't copy other maps' layouts or art.

## 8. Geometry and collision standards
- Visual meshes: collision **off**. Solid surfaces: **BlockingVolumes** with a sticky physical material from the map package.
- Every volume must be convex with outward faces. `world/t3d_world.py` checks this; don't bypass it. A bad volume becomes an invisible sticky slab in RL that UDK doesn't show.
- Collision T3D always carries `bDisableAllRigidBody=False`.
- Align collision with the visuals (same transform source), so the car doesn't float over or sink into surfaces.
- Keep every mesh under 60k render vertices. Avoid hidden or duplicate geometry and huge numbers of tiny actors. Merge where you can.
- Materials: use MaterialInstanceConstants of the game's own parents. New UDK Materials render as the default material in RL.

## 9. UDK bridge operations
- Control UDK only through `bridge/`. Don't inject mouse or keyboard input. Screenshot only the UDK or RL window.
- One bridge command at a time; overlapping calls during a modal dialog crash UDK. `lock.ps1` enforces this across processes: a second caller waits. Don't bypass the bridge scripts. Run long imports in the background and wait for them to finish.
- **Editor session:** before any sequence that depends on which map is open (load, import, build paths, save), run `bridge/session.ps1 begin <Name> -Map <MapName>`, pass `-Session <Name>` to every bridge command, and `session.ps1 end <Name>` when done, also after a failure. While another session holds the editor, your commands are refused: wait or tell the user; never use `-Force` on someone else's session without the user's OK.
- `MAP IMPORTADD` renames the level package after the first actor, so use `write_import()` (it puts the Note named after the map first).
- Big imports keep UDK busy after the command returns. Wait, then confirm by selecting an actor you know by name.

## 10. Kismet and gameplay logic
- Logic is generated as text and written into the **saved** map with `kismet_write.py`. The referenced actors must already be in that saved map.
- After writing, read it back with `kismet_dump.py` and check that the nodes and links are what you intended.
- Use the patterns in `docs/KISMET.md` that are verified in game (HUD text from a CarSpawned chain with no target; Touch with `MaxTriggerCount=0`; zero the velocity after Teleport).
- Think through edge cases: respawn while the timer runs, touching a checkpoint early, finishing twice, the ball touching triggers.

## 11. Verification levels
Always report the **highest level you actually verified**, and how.

| Level | Meaning | How |
|---|---|---|
| 1 | Generator runs without errors | run it |
| 2 | UDK imports without relevant log errors | `udk.ps1 -Import` log check |
| 3 | Visuals match the request | screenshots you looked at (camera marker trick, GUIDE section 4) |
| 4 | Saved package and Kismet are correct | `tools/verify_map.py`, `kismet_dump.py` |
| 5 | Rocket League loads the map without errors | `rl/rl_test_map.py` (load, FellOutOfWorld, PhysMat, missing assets) |
| 6 | Gameplay works as specified | drive it: `rl_record_fast.py` paths, RCON car position, `winshot.ps1` screenshots of checkpoints, HUD, respawn |
| 7 | The user's playtest confirms it | the user says so |

Level 5 does **not** prove gameplay. Scoring, triggers and invisible collision need level 6. Screenshots go stale if the monitor sleeps: if two very different camera shots look identical, verify through the log instead.

## 12. Error handling and recovery
- "UDK shows a dialog I don't know": read it (`udkwin.ps1 read <hwnd>`). If the safe answer is obvious (an informational OK, or a warning about your own change), answer it and add a handler in `Wait-Idle` for next time. If it isn't obvious (anything about saving, overwriting or deleting the user's data), stop and ask the user. Never click without reading.
- UDK crashed or froze: restart it, reload the last saved map, and re-import from the generator. This is why state must live in files.
- An import misbehaved: find the cause in the log first, then fix the generator. Don't patch around it in the editor.
- Rocket League shows an old version: it caches same-named packages, so load a different map first.
- A deployed build is broken: `tools/deploy_map.py --rollback <Map>` restores the last build marked good (`--mark-good` after a level 5 or 6 pass).
- Don't repeat the same failing step. After two failed attempts, change the approach or report the blocker.

## 13. Safety and file protection
- Never modify stock game files. Deploy only with `tools/deploy_map.py` (it writes only to `CookedPCConsole\mods\<Name>\`, backs up the deployed map first, replaces it atomically, checks it, and never deletes the last good build).
- Ask before loading a map in a running game, because the user may be playing.
- Don't overwrite the user's maps or data without a copy. Never write the Kismet output over its input map (the writer refuses).
- Don't change the user's settings files or global config.

## 14. Documentation and knowledge retention
When you learn something the hard way, add it to `docs/GUIDE.md` or `docs/KISMET.md` and label it:
- **[Verified]**: reproduced in UDK and/or Rocket League (say which, and the date).
- **[Limitation]**: a known engine limitation, with how you know.
- **[Failure]**: a reproducible failure condition and its trigger.
- **[Workaround]**: a confirmed workaround, and what it was tested on.
- **[Unverified]**: an observation or guess that hasn't been confirmed yet.

Never promote an [Unverified] item without testing it. Correct or remove entries that turn out to be wrong.

**Project continuity:** every map has `projects/<Map>/` (create it with `tools/new_project.py`). Map-specific knowledge goes there, not into `docs/`:
- `PROJECT.md`: what the map is, names, build command, last working build;
- `DESIGN.md`: approved decisions and intentional dimensions;
- `STATUS.md`: done (with levels), next, known problems, approaches that failed;
- `TESTING.md`: checks and the user's playtest notes.

Update `STATUS.md` before you end a session, so the next agent can continue without asking.

The toolkit repo ignores `projects/<Map>/`. `new_project.py` makes each one its own local git repo (builds and generated output are ignored): commit generator, config and doc changes there after each verified step. Push it only to a private remote, and only if the user asks.

## 15. Definition of completion
Writing a T3D, finishing an import or running a command **does not** mean the feature works. A task is complete when:
- the change exists in the generator or data (reproducible), not only in the editor;
- it reached the level its type needs: level 3 for visual changes; level 6 for gameplay or collision changes (saved with BUILDPATHS, deployed, driven in game);
- `STATUS.md` is updated, plus the docs if you learned something new.

If the game was in use and you couldn't reach level 6, the task is **not complete**. Report the level you did reach, and say what the user should playtest.

## 16. Communication and reporting
- Keep reports short: what changed, what you verified and how, what is still open.
- State the verification level and how you reached it. Never imply a test you didn't run.
- Give the user the exact next action only when it needs them (for example, "playtest ring 12 to 20").
