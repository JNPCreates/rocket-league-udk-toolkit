# Kismet from text

## Why a package writer

- A level T3D can't carry Kismet. `MAP IMPORTADD` / `EDIT PASTE` parse only Map/Level/Actor/Surface blocks, so `Begin Object Class=Seq...` gets skipped.
- No console command imports into Kismet. The sequence factory is only used by the Kismet window's own paste, and "Paste Here" uses the real mouse position.
- `Sequence.SequenceObjects` is `const`, so `SET` can't build it.

So `kismet/pkgwriter` writes the objects **straight into the saved `.udk`**. (verified: a no-op rewrite is byte-identical; the result loads in UDK and runs in Rocket League)

```powershell
python -I kismet\pkgwriter\kismet_write.py <base.udk> <kismet.t3d> <out.udk>
python -I kismet\logic\kismet_dump.py <out.udk>        # read it back
```

- The base map must already have a `Main_Sequence`. The RLMM Template_Soccar has one; otherwise open Kismet once in that map and save.
- The base map must already contain every actor that the Kismet references (TriggerVolumes, PathNodes, InterpActors). The writer stops with `unresolved reference` if one is missing.
- The writer reads class defaults from `<UDK_ROOT>\UDKGame\Script\*.u` and writes properties the way UDK saves them (only values that differ from the class default object).
- References to content in other packages (a MaterialInstanceConstant, for example) become imports of the map.
- Optional: `--ref-map other.udk` (or `RLUDK_REF_MAP`) lends export flags for classes the base map has never used.

## Text format

This is the same as the native Kismet copy format: a flat list of objects. Fields you leave out keep the class defaults.

```
Begin Object Class=SeqEvent_Touch Name=SeqEvent_Touch_9000
   Originator=TriggerVolume'MY_Volume'
   MaxTriggerCount=0
   ReTriggerDelay=0.500000
   OutputLinks(0)=(Links=((LinkedOp=SeqAct_Teleport'SeqAct_Teleport_9001',InputLinkIdx=0)),LinkDesc="Touched")
   ObjInstanceVersion=2
   ParentSequence=Sequence'Main_Sequence'
   ObjPosX=0
   ObjPosY=0
   Name="SeqEvent_Touch_9000"
   ObjectArchetype=SeqEvent_Touch'Engine.Default__SeqEvent_Touch'
End Object
```
Full example: `examples/minimal_touch_teleport/` (the Kismet plus the actors it needs).

Rules:
- A port index is the position in the class's default InputLinks/OutputLinks/VariableLinks. `SequenceAction` adds a `Target` variable link at index 0 unless the class empties it. For example, Teleport has Target and Destination; SetInt has Value and Target. `logic/gen_kismet.py` holds a port table.
- `ActivateDelay=` on an output link delays that impulse. Use it to make polling loops.
- TAGame nodes use the archetype `TAGame.Default__<Class>`.
- Give generated objects a high numeric suffix (`_9000+`) so they don't clash with existing names.

## Patterns that work in Rocket League (verified)

- **Checkpoints:** `SeqEvent_Touch` per TriggerVolume with `MaxTriggerCount=0`. The default `bPlayerOnly=True` means the ball doesn't fire it. For a strict order, use `CompareInt(next == i)` and then `SetInt next = i+1`.
- **Respawn:** `SeqVar_ObjectList` of PathNodes, then `Access ObjectList` (At Index), then `SeqAct_Teleport` (Target = `SeqVar_Player`). Teleport keeps the car's velocity, so set it to zero afterwards.
- **Reset button:** start from `SeqEvent_CarSpawned_TA`, then poll `SeqAct_IsActionPressed_TA` with ActionName `ChatPreset1` (D-pad up) and a small `ActivateDelay`. Detect the release with a second check. Action names: ThrottleForward/Reverse, SteerLeft/Right, Boost, Jump, Handbrake, SecondaryCamera, ResetTraining, ChatPreset1-4, and more.
- **Fail zone:** a big TriggerVolume under the course, wired to respawn. (KillZ respawns the car the normal way instead.)
- **Timer:** `SeqAct_Timer` pushes the elapsed time into the linked Float every tick.
- **HUD text (`SeqAct_DrawText`):** text shows only when the chain is started by `SeqEvent_CarSpawned_TA` and the DrawText has **no target**. Text fired from a LevelLoaded loop with a `SeqVar_Player` target does NOT show. For a live value, use one Show per 0.1 s tick with a life of tick+0.01 and no Hide node. At 1280x720, X offset about -560 is a safe left margin (-600 still clips).
- **Saving progress between sessions** needs the community "MEP" BakkesMod plugin (savedata/loaddata through a Kismet string variable). Values that only last one session work without it.

## Generator

`logic/gen_kismet_v2.py config.json --out prefix` writes two files:
- `prefix_kismet.t3d`: the logic, for the writer.
- `prefix_actors.t3d`: ring and pad TriggerVolumes, the fail plane and respawn PathNodes. Import these into the map **before** saving and writing the Kismet.

It covers ordered rings with missed-ring detection, checkpoint pads, respawn on the last pad, reset buttons, an optional timeout, run timer, best time and a ring counter on the HUD. Every config key is in `examples/ring_course/example_course_v2.json`. The docstring at the top of the generator explains the logic.
