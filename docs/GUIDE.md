# Guide: driving UDK 2015 for Rocket League maps

Marks: (verified) = it was run in the editor and/or in Rocket League. Everything else is a reasoned guess.

## 1. The bridge (`bridge/udk.ps1`)

- Finds the `UDK` process and its main window (title contains "Unreal Development Kit"). The command box is the widest `Edit` control whose parent is a `ComboBox`.
- Sends the command with `WM_SETTEXT`, then posts `WM_CHAR` Enter. It never moves the mouse, presses keys, uses the clipboard or changes focus.
- `Wait-Idle` runs before and after every command. It checks for visible pop-ups from UDK and needs two quiet checks in a row (default timeout 600 s). It handles these dialogs on its own:
  `Incompatible FBX`, the `Message` "successfully saved", `Many Actors`, `Map Check`, `Confirm Save As`, `Lighting Build Options`, `Lighting Results`, `Load Errors`, `Updating Changed Materials` (Cancel), `Overwrite existing`. Busy windows (`Please Wait`, `Progress`, `Compiling`, `Building`, `Save As`, `Open`) just mean wait.
- **Unknown dialogs throw** with their full text, so nothing gets clicked blindly. To support a new one, run `udkwin.ps1 list` and `udkwin.ps1 read <hwnd>`, then add an `elseif` in `Wait-Idle` (when to do that: AGENTS.md section 12).
- **Lock:** every bridge script (and `udkwin.ps1 click`) takes the named mutex in `lock.ps1`, so calls from different terminals or agents queue up. That protects single commands only.
- **Session:** `session.ps1 begin <Name> -Map <MapName>` reserves the editor for a whole sequence. Until `session.ps1 end <Name>`, commands without `-Session <Name>` (or `$env:RLUDK_SESSION`) are refused, and `udksave.ps1` refuses to save under another map name. A session idle for 20 minutes expires. The session file is `%TEMP%\rludk_session.json`.
- **Import log check:** after `-Import`, `udk.ps1` flushes the log and prints any `Unknown property` / `Failed to compile` / `Failed to find object` / `Failed to load` lines from that import.

```powershell
.\bridge\udk.ps1 'ACTOR SELECT NONE'
.\bridge\udk.ps1 -Import C:\work\level.t3d          # = MAP IMPORTADD FILE="..."
.\bridge\udk.ps1 -File C:\work\commands.txt         # one command per line, '#' comments
.\bridge\udk.ps1 'FLUSHLOG'; Get-Content $env:UDK_ROOT\UDKGame\Logs\Launch.log -Tail 80
```

The log is buffered, so send `FLUSHLOG` before reading it. After every import, grep the log for `Unknown property` and `Failed to compile`.

## 2. Editor commands (verified)

| Command | Notes |
|---|---|
| `MAP LOAD FILE="x.udk"` | Loads a map. Use it for `.umap` too: UDK ignores a `.umap` given on the command line. |
| `MAP IMPORTADD FILE="x.t3d"` | Adds the T3D's actors to the open map. **Renames the level package after the first actor** (see section 4). |
| `ACTOR SELECT ALL` / `NONE` / `OFCLASS CLASS=X` / `NAME=X` | `NAME=` replaces the selection (one actor at a time). |
| `ACTOR DELETE`, `ACTOR HIDE SELECTED`, `ACTOR UNHIDE ALL` | |
| `EDIT COPY` / `EDIT PASTE` | Uses the Windows clipboard. Avoid it if a person is working on the same PC; `udkmove.ps1` saves and restores the clipboard. |
| `CAMERA SNAP` / `CAMERA ALIGN` | Moves the viewport camera to the selected actor. |
| `NEW STATICMESH FILE=x.fbx PACKAGE=P GROUP=G NAME=N` | FBX import |
| `NEW TEXTURE2D FILE=x.png PACKAGE=P GROUP=G NAME=N COMPRESSIONSETTINGS=TC_Normalmap SRGB=False LODGROUP=TEXTUREGROUP_World` | Texture import with options |
| `OBJ SAVEPACKAGE PACKAGE=P FILE=x.upk SILENT=TRUE` | Fails on packages that are only partly loaded from disk ("partially loaded"). Build a package fresh in one session, or load all of its objects first. |
| `BUILDPATHS` | **Required before every save for Rocket League** (see section 6) |
| `BUILDLIGHTING` | Works through the bridge. Slow (minutes), so only run it when you need it. |
| `FLUSHLOG` | |

**Crash list:** `ACTOR ADD CLASS=...` with no viewport click first; `OBJ EXPORT` with `.T3DMAT` / `PACKAGE=`; sending commands while a modal dialog is open; saving a map with lights whose T3D had `Components(n)=` lines.

## 3. Saving and creating maps

- `udksave.ps1 -Path X.udk` opens File > Save As through `WM_COMMAND` (the menu id comes from `GetMenu`; `-ListMenu` prints them all). It fills in the native dialog with `WM_SETTEXT` and presses Save. It closes stale `Save As` / `Map Check` windows first.
- UDK's File > New Level is a WPF dialog that window messages can't drive. To make a new map, load any map, Save As under the new name, then `MAP LOAD` the new file.
- There is no silent map save. File > Save Current Level still asks for a path when the map was opened with `MAP LOAD`. `OBJ SAVEPACKAGE` on a map package writes an empty 129-byte file, so **never use it for maps**. UDK.exe has no `MAP SAVE` exec.
- `Launch.log` "Save=N" is in **milliseconds**.

## 4. T3D that works

- Rotation is in units of 65536 per 360 degrees.
- **Package rename quirk:** `MAP IMPORTADD` renames the level package to the name of the first actor in the file. If your meshes live inside the map package (`StaticMesh'MyMap.Ring'`), make the **first actor a `Note` named exactly like the map**. Otherwise every reference fails with "Failed to find object".
- **Inline materials:** each actor carries its own `Begin Object Class=Material` block. References from one actor to another actor's material don't resolve, and `Note` actors don't create sub-objects.
- **Lights:** keep the light component block and `LightComponent=`, but write **no** `Components(n)=` lines. Otherwise UDK crashes on save.
- **Material gotchas** (an unknown property is only a warning, so it fails silently):
  `MaterialExpressionMultiply` has no `ConstB`; `Constant3Vector` takes `R=`/`G=`/`B=` lines directly; a `TextureSample` used as a colour needs `Mask=1,MaskR=1,MaskG=1,MaskB=1`; Desaturation input is `Percent`; Clamp has `Min`/`Max` *inputs*; `WorldNormal` doesn't compile, so use `Transform(Tangent->World)` of `Constant3Vector(0,0,1)`. Define each expression before anything references it.
- **Camera trick:** import a `Note` with Location/Rotation, `CAMERA SNAP`, then `ACTOR DELETE`. Then take a screenshot with `udkwin.ps1 shot out.png` (PrintWindow of the UDK window only). If the monitor sleeps, the viewport stops rendering and screenshots go stale.

Minimal StaticMeshActor:
```
Begin Map
   Begin Level
      Begin Actor Class=StaticMeshActor Name=Block1 Archetype=StaticMeshActor'Engine.Default__StaticMeshActor'
         Begin Object Class=StaticMeshComponent Name=StaticMeshComponent0 ObjName=StaticMeshComponent_0 Archetype=StaticMeshComponent'Engine.Default__StaticMeshActor:StaticMeshComponent0'
            StaticMesh=StaticMesh'EngineMeshes.Cube'
            Name="StaticMeshComponent_0"
            ObjectArchetype=StaticMeshComponent'Engine.Default__StaticMeshActor:StaticMeshComponent0'
         End Object
         StaticMeshComponent=StaticMeshComponent'StaticMeshComponent_0'
         Components(0)=StaticMeshComponent'StaticMeshComponent_0'
         Location=(X=0,Y=0,Z=200)
         Rotation=(Pitch=0,Yaw=0,Roll=0)
         DrawScale=2.0
         CollisionComponent=StaticMeshComponent'StaticMeshComponent_0'
         Name="Block1"
         ObjectArchetype=StaticMeshActor'Engine.Default__StaticMeshActor'
      End Actor
   End Level
Begin Surface
End Surface
End Map
```

## 5. Meshes

- Export FBX from Blender with `global_scale=0.01` (`apply_unit_scale=True`). Otherwise UDK imports meshes 100x too big.
- UDK static meshes use 16-bit index buffers. A mesh with more than 65,535 **render** vertices draws garbage "beam" triangles. Render vertices are unique position+normal+uv0+uv1 corners, not FBX vertices. Split big meshes into parts of 60k or fewer.
- `EngineMeshes.Cube` ships with the game, so it is a safe marker mesh.

## 6. Rocket League rules (verified in game)

- **BUILDPATHS before saving.** Without it: "NavigationPointList not set up", Pylon/PlayerStarts not found, broken spawns.
- **Materials:** RL can't compile new UDK Materials ("Default Material will be used"). Use MaterialInstanceConstants of the game's existing parent materials, or reference stock assets by exact path. Very bright emissive materials clip to white in RL.
- **Base map:** start from the RLMM `Template_Soccar`. Its collision, spawns, pylon, goals and boost work in game.
- **Collision:**
  - Visual meshes you don't want to drive on: set collision off (`CollideActors`/`BlockRigidBody` False). Otherwise the result is "Accessed None PhysMat", then a FellOutOfWorld reset loop.
  - Your own solid objects: generated **BlockingVolumes** with a sticky physical material. They can be `HiddenGame`.
  - **A StaticMeshActor defaults to `bDisableAllRigidBody=TRUE`, and `EDIT COPY` drops an explicit False.** Any copied or pasted collision actor silently loses physics. Always write `bDisableAllRigidBody=False` into collision T3D.
  - Generated volumes **must be convex with outward-facing faces**. A malformed piece becomes a huge invisible sticky slab in RL while UDK shows nothing. Build every piece from its convex hull.
- **Map cache:** RL caches a package with the same name. Reloading right after you replace the file can test the OLD version. Load a different map first (`rl_test_map.py --flush OtherMap`).
- **Testing:** maps go in `CookedPCConsole\mods\<Name>\<Name>.upk` (loaded by the BakkesMod Workshop Map Loader). Never overwrite stock maps. Car position: `python rl\rl_rcon.py 'unreal_command "getall Car_Freeplay_TA Location"'`; the result lands in RL's `Launch.log`.

- **Colours:** lit or reflective MICs can render with a different colour cast in RL. A dependable colour: a vertex-coloured mesh with a stock *vertex-colour* light MIC (for example, an `..._VC_MIC` from the game's packages).
- **Logic:** checkpoint trigger columns can overlap the route. A checkpoint touched before its rings are done must be ignored, not counted as a missed ring.

## 7. Big imports

A paste or import of thousands of actors keeps UDK busy after the command returns. Wait (`FLUSHLOG` + about 30 s) before the next command. Then check the import by selecting an actor you know by name.
