# <MapName>

**One line:** <what the map is and what the player does>

- Package / map name: `<MapName>` (actor prefix `<MM_>`)
- Base map: <Template_Soccar / other>
- Saved map: `<UDK_ROOT>\UDKGame\Content\Maps\<MapName>\<MapName>.udk`
- Build command: `<e.g. powershell generators\build.ps1>`, takes about <N> min
- Last working build: named in `builds\LAST_GOOD.txt` (set with `deploy_map.py --mark-good`); verification level <n>

## Folders
config/ (data: layout, course, settings) · generators/ (scripts that write T3D/Kismet) · assets/ (meshes, textures you made)
generated/ (output, can be rebuilt) · screenshots/ · builds/ (versioned .upk, written by tools/deploy_map.py)
