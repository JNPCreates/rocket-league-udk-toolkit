"""Helpers to write level T3D for UDK 2015 / Rocket League maps (import with bridge/udk.ps1 -Import, no clipboard).

    from t3d_world import volume, mesh_actor, write_import
    actors = [volume('Wall1', points_world, "PhysicalMaterial'MyMap.PhysicalMaterials.StickyWalls'"),
              mesh_actor('Deco1', "StaticMesh'MyMap.Props.Rock'", (0, 0, 0))]
    write_import('MyMap', actors, r'C:\\work\\mymap.t3d')

Rules baked in (all verified in Rocket League):
- write_import puts a Note named like the map package FIRST: MAP IMPORTADD renames the level package after the first actor.
- volume() builds the CONVEX HULL of the points with outward faces. A non-convex or flipped face looks fine in UDK but
  becomes a huge invisible sticky slab in RL. check_convex() asserts it. Needs scipy.
- Collision actors carry bDisableAllRigidBody=False (the StaticMeshActor default is True and EDIT COPY drops it).
- mesh_actor() defaults to collision OFF (visual only). Make solids with volume(); RL can't clear UseSimple* on new meshes.
"""
import math


def _sub(a, b): return [a[i] - b[i] for i in range(3)]
def _dot(a, b): return sum(a[i] * b[i] for i in range(3))
def _cross(a, b): return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
def _norm(a):
    l = math.sqrt(_dot(a, a)) or 1.0
    return [x / l for x in a]
def _f(v): return ','.join(f'{x:+013.6f}' for x in v)


def hull_faces(points):
    """Convex hull of the points as triangles (outward orientation is fixed in _poly)."""
    from scipy.spatial import ConvexHull
    h = ConvexHull(points)
    return [[list(h.points[i]) for i in tri] for tri in h.simplices]


def check_convex(faces, eps=0.5):
    """Raise if any vertex lies outside any face plane (= non-convex or flipped face)."""
    allv = [v for fc in faces for v in fc]
    c = [sum(v[i] for v in allv) / len(allv) for i in range(3)]
    for fc in faces:
        n = _norm(_cross(_sub(fc[1], fc[0]), _sub(fc[2], fc[0])))
        if _dot(n, _sub(fc[0], c)) < 0:
            n = [-x for x in n]
        for v in allv:
            if _dot(n, _sub(v, fc[0])) > eps:
                raise ValueError(f'volume not convex: vertex {v} is outside a face plane')


def _poly(verts, center, link):
    c = [sum(v[i] for v in verts) / len(verts) for i in range(3)]
    n = [0.0, 0.0, 0.0]
    for i in range(len(verts)):  # Newell normal
        a, b = verts[i], verts[(i + 1) % len(verts)]
        n[0] += (a[1] - b[1]) * (a[2] + b[2]); n[1] += (a[2] - b[2]) * (a[0] + b[0]); n[2] += (a[0] - b[0]) * (a[1] + b[1])
    n = _norm(n)
    if _dot(n, _sub(c, center)) < 0:
        verts = verts[::-1]; n = [-x for x in n]
    if _dot(_norm(_cross(_sub(verts[1], verts[0]), _sub(verts[2], verts[1]))), n) < 0:   # UE3 winding
        verts = verts[::-1]
    u = _norm(_sub(verts[1], verts[0])); w = _cross(n, u)
    s = f'               Begin Polygon Flags=3584 Link={link}\n                  Origin   {_f(verts[0])}\n                  Normal   {_f(n)}\n'
    s += f'                  TextureU {_f(u)}\n                  TextureV {_f(w)}\n' + ''.join(f'                  Vertex   {_f(p)}\n' for p in verts)
    return s + '               End Polygon\n'


def volume(name, points, physmat='None', tag='Collision', hidden_game=True):
    """BlockingVolume from world-space points (convex hull). physmat e.g. "PhysicalMaterial'MyMap.PhysicalMaterials.StickyWalls'"
    (the physical material must live in the map package)."""
    loc = [sum(p[i] for p in points) / len(points) for i in range(3)]
    faces = [[_sub(v, loc) for v in fc] for fc in hull_faces(points)]
    check_convex(faces)
    polys = ''.join(_poly(fc, [0, 0, 0], k) for k, fc in enumerate(faces))
    return f'''      Begin Actor Class=BlockingVolume Name={name} Archetype=BlockingVolume'Engine.Default__BlockingVolume'
         Begin Object Class=BrushComponent Name=BrushComponent0 ObjName=BrushComponent_{name} Archetype=BrushComponent'Engine.Default__BlockingVolume:BrushComponent0'
            Brush=Model'Model_{name}'
            ReplacementPrimitive=None
            RBChannel=RBCC_BlockingVolume
            CollideActors=True
            BlockActors=True
            BlockNonZeroExtent=True
            BlockRigidBody=True
            bDisableAllRigidBody=False
            PhysMaterialOverride={physmat}
            Name="BrushComponent_{name}"
            ObjectArchetype=BrushComponent'Engine.Default__BlockingVolume:BrushComponent0'
         End Object
         Begin Brush Name=Model_{name}
            Begin PolyList
{polys}            End PolyList
         End Brush
         Brush=Model'Model_{name}'
         BrushComponent=BrushComponent'BrushComponent_{name}'
         Components(0)=BrushComponent'BrushComponent_{name}'
         CollisionComponent=BrushComponent'BrushComponent_{name}'
         Location=(X={loc[0]:.6f},Y={loc[1]:.6f},Z={loc[2]:.6f})
         bHiddenGame={hidden_game}
         Tag="{tag}"
         Name="{name}"
         ObjectArchetype=BlockingVolume'Engine.Default__BlockingVolume'
      End Actor
'''


def box_points(center, size, yaw_deg=0.0):
    """8 corners of a box (size = full extents), rotated around Z."""
    cx, cy, cz = center; hx, hy, hz = (s / 2 for s in size)
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    return [[cx + x * c - y * s, cy + x * s + y * c, cz + z] for x in (-hx, hx) for y in (-hy, hy) for z in (-hz, hz)]


def mesh_actor(name, mesh, loc, rot=(0, 0, 0), scale=1.0, materials=(), collide=False):
    """StaticMeshActor. rot = (pitch, yaw, roll) in UE units (65536 = 360 deg). materials = MIC paths of the GAME's
    materials (RL can't compile new UDK Materials)."""
    mats = ''.join(f'            Materials({i})={m}\n' for i, m in enumerate(materials))
    col = '' if collide else '            CollideActors=False\n            BlockActors=False\n            BlockRigidBody=False\n'
    return f'''      Begin Actor Class=StaticMeshActor Name={name} Archetype=StaticMeshActor'Engine.Default__StaticMeshActor'
         Begin Object Class=StaticMeshComponent Name=StaticMeshComponent0 ObjName=StaticMeshComponent_0 Archetype=StaticMeshComponent'Engine.Default__StaticMeshActor:StaticMeshComponent0'
            StaticMesh={mesh}
{mats}{col}            bDisableAllRigidBody={'False' if collide else 'True'}
            Name="StaticMeshComponent_0"
            ObjectArchetype=StaticMeshComponent'Engine.Default__StaticMeshActor:StaticMeshComponent0'
         End Object
         StaticMeshComponent=StaticMeshComponent'StaticMeshComponent_0'
         Components(0)=StaticMeshComponent'StaticMeshComponent_0'
         Location=(X={loc[0]:.6f},Y={loc[1]:.6f},Z={loc[2]:.6f})
         Rotation=(Pitch={int(rot[0])},Yaw={int(rot[1])},Roll={int(rot[2])})
         DrawScale={scale}
         CollisionComponent=StaticMeshComponent'StaticMeshComponent_0'
{'' if collide else '         bCollideActors=False' + chr(10) + '         bBlockActors=False' + chr(10)}         Name="{name}"
         ObjectArchetype=StaticMeshActor'Engine.Default__StaticMeshActor'
      End Actor
'''


def write_import(package, actor_blocks, out_path):
    """One T3D file for MAP IMPORTADD; the first actor is a Note named like the map package."""
    note = (f"      Begin Actor Class=Note Name={package} Archetype=Note'Engine.Default__Note'\n"
            f"         Location=(X=0,Y=0,Z=-500)\n         Name=\"{package}\"\n         ObjectArchetype=Note'Engine.Default__Note'\n      End Actor\n")
    with open(out_path, 'w', encoding='latin-1') as fh:
        fh.write('Begin Map\n   Begin Level\n' + note + ''.join(actor_blocks) + '   End Level\nBegin Surface\nEnd Surface\nEnd Map\n')
    return out_path


def merge_t3d(package, paths, out_path):
    """Merge the actors of several level T3D files into one import file (Note first)."""
    blocks = []
    for p in paths:
        t = open(p, encoding='latin-1').read()
        blocks.append(t[t.index('      Begin Actor '):t.rindex('   End Level')])
    return write_import(package, blocks, out_path)


if __name__ == '__main__':
    import sys, os
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.environ.get('TEMP', '.'), 'demo_world.t3d')
    acts = [volume('Demo_Floor', box_points((0, 0, -50), (4000, 4000, 100))),
            volume('Demo_Ramp', box_points((0, 1500, 150), (800, 1200, 300), yaw_deg=30)),
            mesh_actor('Demo_Marker', "StaticMesh'EngineMeshes.Cube'", (0, 0, 300), scale=2.0)]
    print('wrote', write_import('MyMap', acts, out))
