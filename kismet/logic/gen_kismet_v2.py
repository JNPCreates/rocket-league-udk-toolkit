"""Ring-course Kismet generator v2 (rings in order + checkpoint pads + always-on HUD).

Input: config JSON (made by course_to_kismet_v2.py, or by hand; small sample with all keys: example_course_v2.json).
Output (prefix from --out):
  <prefix>_kismet.t3d   Kismet clipboard text (write into a saved map with kismet_write_v2.py / kismetwriter.py)
  <prefix>_actors.t3d   level T3D: ring + pad TriggerVolumes (cylinders), fail-plane box, respawn PathNodes. Paste/import
                        these BEFORE writing the Kismet: the Kismet references them by name.

Logic (all ints are 0-based indices; N rings, P pads, pad 0 = start platform):
  SR_NextRing   index of the ring that must be passed next (0..N; N = finished)
  SR_Pad        last reached pad (0..P-1; P = finished)
  SR_ResetRing  ring index to expect again after a respawn (= first ring after the last reached pad)
  * Ring i touched: CompareInt(SR_NextRing, i)
        ==  -> SR_NextRing = i+1, highlight refresh; i==0 starts the run timer; i==N-1 finishes (time frozen, FINISHED text,
               SR_Pad = P, SR_ResetRing = 0 so the next respawn restarts at the start).
        <   -> ring i is ahead of the expected one = missed ring -> "MISSED RING" + RESPAWN.
        >   -> earlier ring passed again: ignored.
  * Pad j>=1 touched (0.1 s later, so a ring trigger at the same spot is counted first): only if SR_Pad == j-1:
        SR_NextRing >= pad.next_ring -> SR_Pad = j, SR_ResetRing = pad.next_ring, "CHECKPOINT j" for 2 s.
        SR_NextRing <  pad.next_ring -> ignored (the route may pass over a checkpoint island early; skipped rings are
                                           still caught by the ring triggers).
  * RESPAWN (fail plane, missed ring, reset button(s), car spawned/demolished, optional timeout):
        SR_Pad >= P -> SR_Pad = 0;  SR_NextRing = SR_ResetRing;  Teleport player to marker[SR_Pad] (rotation too);
        Set Velocity 0 on the car (now and 0.1 s later);  SR_Pad == 0 -> timer stopped and set to 0 (new run).
  * HUD (from level load / first car spawn, every hud.tick s): run time -> "m:ss.t" with integer math, "RING x / N".
        DrawText needs a Target (the PlayerController handles OnDrawText; v1 had none, so nothing was drawn).
        Two Show nodes per line alternate (Switch, looping) and each Show lives 1.8 ticks; one Hide node per line, fired at
        the START of each tick (before the Show at the end of the chain), removes the oldest entry with that MessageOffset. Robust whether or not a still-active latent DrawText accepts a new Show.
  * Reset buttons: IsActionPressed_TA polled every poll s with release detection; one loop per action name.
  * Optional timeout (default off): restarted at every ring pass with the timeout of the next ring's section; stopped on
    respawn and finish (so an idle car at a pad never loops).
  * Optional next-ring highlight: SetMaterial(highlight) on the expected ring actor, normal material on the others.
    Only DynamicSMActor subclasses (InterpActor, KActor) implement OnSetMaterial; on a StaticMeshActor it does nothing.

Usage: python -I gen_kismet_v2.py cfg.json --out out/course_v2
"""
import argparse, json, math, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_kismet import marker_actor, rot_txt, loc_txt, q  # noqa: E402  (v1 helpers, unchanged)

# class -> (package, ObjInstanceVersion, inputs, outputs, variables). Versions = GetObjClassVersion() summed over the
# class chain in Development/Src (same values UDK stored in a published community ring map for the classes both use).
CLASSES = {
    'SeqEvent_Touch':            ('Engine', 2, [], ['Touched', 'UnTouched', 'Empty'], ['Instigator']),
    'SeqEvent_CarSpawned_TA':    ('TAGame', 1, [], ['Out'], ['Instigator']),
    'SeqEvent_PlayerSpawned':    ('Engine', 1, [], ['Out'], ['Instigator', 'Spawn Point']),
    'SeqEvent_RemoteEvent':      ('Engine', 2, [], ['Out'], ['Instigator']),
    'SeqEvent_LevelLoaded':      ('Engine', 3, [], ['Loaded and Visible', 'Beginning of Level', 'Level Reset'], []),
    'SeqCond_CompareInt':        ('Engine', 1, ['In'], ['A <= B', 'A > B', 'A == B', 'A < B', 'A >= B'], ['A', 'B']),
    'SeqAct_SetInt':             ('Engine', 2, ['In'], ['Out'], ['Value', 'Target']),
    'SeqAct_SetFloat':           ('Engine', 2, ['In'], ['Out'], ['Value', 'Target']),
    'SeqAct_SetString':          ('Engine', 1, ['In'], ['Out'], ['Value', 'Target']),
    'SeqAct_AddInt':             ('Engine', 1, ['In'], ['Out'], ['A', 'B', 'IntResult', 'FloatResult']),
    'SeqAct_SubtractInt':        ('Engine', 1, ['In'], ['Out'], ['A', 'B', 'IntResult', 'FloatResult']),
    'SeqAct_MultiplyInt':        ('Engine', 1, ['In'], ['Out'], ['A', 'B', 'IntResult', 'FloatResult']),
    'SeqAct_DivideInt':          ('Engine', 1, ['In'], ['Out'], ['A', 'B', 'IntResult', 'FloatResult']),
    'SeqAct_MultiplyFloat':      ('Engine', 1, ['In'], ['Out'], ['A', 'B', 'FloatResult', 'IntResult']),
    'SeqAct_DivideFloat':        ('Engine', 1, ['In'], ['Out'], ['A', 'B', 'FloatResult', 'IntResult']),
    'SeqAct_CastToInt':          ('Engine', 1, ['In'], ['Out'], ['Int', 'Result']),
    'SeqAct_AccessObjectList':   ('Engine', 1, ['Random', 'First', 'Last', 'At Index'], ['Out'], ['Object List', 'Index', 'Output Object']),
    'SeqAct_Teleport':           ('Engine', 2, ['In'], ['Out'], ['Target', 'Destination', 'Teleport Volumes']),
    'SeqAct_SetVelocity':        ('Engine', 1, ['In'], ['Out'], ['Target', 'Velocity Dir', 'Velocity Mag']),
    'SeqAct_SetCarTransform_TA': ('TAGame', 1, ['Set'], ['Out'], ['Instigator', 'Transform']),
    'SeqAct_SetMaterial':        ('Engine', 1, ['In'], ['Out'], ['Target']),
    'SeqAct_IsActionPressed_TA': ('TAGame', 1, ['Check'], ['True', 'False'], ['Instigator']),
    'SeqAct_Gate':               ('Engine', 1, ['In', 'Open', 'Close', 'Toggle'], ['Out'], []),
    'SeqAct_Switch':             ('Engine', 1, ['In'], ['Link 1'], ['Index']),      # outputs grow with LinkCount
    'SeqAct_Delay':              ('Engine', 1, ['Start', 'Stop', 'Pause'], ['Finished', 'Aborted'], ['Duration']),
    'SeqAct_Timer':              ('Engine', 1, ['Start', 'Stop'], ['Out'], ['Time']),
    'SeqAct_ConvertToString':    ('Engine', 2, ['In'], ['Out'], ['Inputs', 'Output']),
    'SeqAct_DrawText':           ('Engine', 3, ['Show', 'Hide'], ['Out'], ['Target', 'String']),
    'SeqVar_Int':                ('Engine', 1, None, None, None),
    'SeqVar_Float':              ('Engine', 1, None, None, None),
    'SeqVar_String':             ('Engine', 1, None, None, None),
    'SeqVar_Object':             ('Engine', 1, None, None, None),
    'SeqVar_ObjectList':         ('Engine', 1, None, None, None),
    'SeqVar_Player':             ('Engine', 1, None, None, None),
}


def outputs_of(o):
    outs = CLASSES[o['cls']][3]
    if o['cls'] == 'SeqAct_Switch':
        return ['Link %d' % (i + 1) for i in range(o.get('n_out', 1))]
    return outs


class Kismet:
    def __init__(self, name_base=9000, parent='Main_Sequence'):
        self.objs, self.by_name, self.counter, self.parent = [], {}, name_base, parent

    def add(self, cls, x, y, props=(), comment=None, n_out=None):
        assert cls in CLASSES, cls
        name = f'{cls}_{self.counter}'; self.counter += 1
        o = dict(cls=cls, name=name, props=list(props), x=int(x), y=int(y), out={}, var={}, delay={})
        if n_out:
            o['n_out'] = n_out
        if comment:
            o['props'].append(f'ObjComment={q(comment)}')
        self.objs.append(o); self.by_name[name] = o
        return name

    def link(self, src, out_port, dst, in_port, delay=0.0):
        so, do = self.by_name[src], self.by_name[dst]
        oi = out_port if isinstance(out_port, int) else outputs_of(so).index(out_port)
        ii = in_port if isinstance(in_port, int) else CLASSES[do['cls']][2].index(in_port)
        lst = so['out'].setdefault(oi, [])
        if (dst, ii) not in lst:
            lst.append((dst, ii))
        if delay:
            assert so['delay'].get(oi, delay) == delay, f'{src} out {oi}: conflicting ActivateDelay'
            so['delay'][oi] = delay

    def var(self, op, port, var_name):
        o = self.by_name[op]
        pi = port if isinstance(port, int) else CLASSES[o['cls']][4].index(port)
        o['var'].setdefault(pi, []).append(var_name)

    def ref(self, name):
        return f"{self.by_name[name]['cls']}'{name}'"

    def text(self):
        L = []
        for o in self.objs:
            cls = o['cls']; pkg, ver, ins, outs, vars_ = CLASSES[cls]
            L.append(f'Begin Object Class={cls} Name={o["name"]}')
            L += ['   ' + p for p in o['props']]
            if outs is not None:
                outs = outputs_of(o)
                idxs = set(o['out']) | set(o['delay'])
                if cls == 'SeqAct_Switch':
                    idxs |= set(range(len(outs)))      # new Switch outputs must carry their LinkDesc
                for i in sorted(idxs):
                    links = ','.join(f"(LinkedOp={self.ref(n)},InputLinkIdx={ii})" for n, ii in o['out'].get(i, []))
                    extra = f",ActivateDelay={o['delay'][i]:.6f}" if i in o['delay'] else ''
                    head = f'Links=({links}),' if links else ''
                    L.append(f'   OutputLinks({i})=({head}LinkDesc={q(outs[i])}{extra})')
                for i in sorted(o['var']):
                    lv = ','.join(self.ref(n) for n in o['var'][i])
                    L.append(f'   VariableLinks({i})=(LinkedVariables=({lv}),LinkDesc={q(vars_[i])})')
            L += [f'   ObjInstanceVersion={ver}', f"   ParentSequence=Sequence'{self.parent}'",
                  f'   ObjPosX={o["x"]}', f'   ObjPosY={o["y"]}', f'   Name={q(o["name"])}',
                  f"   ObjectArchetype={cls}'{pkg}.Default__{cls}'", 'End Object']
        return '\r\n'.join(L) + '\r\n'


# ------------------------------------------------------------------------------------------------ level actors
def _orient(face, normal):
    """Order the vertices so (v1-v0) x (v2-v0) points along the outward normal (same convention as gen_kismet.box_polys)."""
    a, b, c = face[0], face[1], face[2]
    u = [b[i] - a[i] for i in range(3)]; v = [c[i] - a[i] for i in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    return face if sum(n[i] * normal[i] for i in range(3)) > 0 else face[::-1]


def _poly_lines(faces):
    f = lambda v: ','.join(f'{c:+013.6f}' for c in v)
    out = []
    for normal, vs in faces:
        vs = _orient(vs, normal)
        ax = max(range(3), key=lambda i: abs(normal[i]))
        tu = (0, 1, 0) if ax == 0 else (1, 0, 0)
        tv = (0, 1, 0) if ax == 2 else (0, 0, -1)
        out += ['               Begin Polygon', f'                  Origin   {f(vs[0])}', f'                  Normal   {f(normal)}',
                f'                  TextureU {f(tu)}', f'                  TextureV {f(tv)}']
        out += [f'                  Vertex   {f(v)}' for v in vs] + ['               End Polygon']
    return out


def box_faces(hx, hy, hz):
    c = lambda sx, sy, sz: (sx * hx, sy * hy, sz * hz)
    return [((-1, 0, 0), [c(-1, -1, -1), c(-1, -1, 1), c(-1, 1, 1), c(-1, 1, -1)]),
            ((1, 0, 0), [c(1, -1, -1), c(1, -1, 1), c(1, 1, 1), c(1, 1, -1)]),
            ((0, -1, 0), [c(-1, -1, -1), c(-1, -1, 1), c(1, -1, 1), c(1, -1, -1)]),
            ((0, 1, 0), [c(-1, 1, -1), c(-1, 1, 1), c(1, 1, 1), c(1, 1, -1)]),
            ((0, 0, -1), [c(-1, -1, -1), c(-1, 1, -1), c(1, 1, -1), c(1, -1, -1)]),
            ((0, 0, 1), [c(-1, -1, 1), c(-1, 1, 1), c(1, 1, 1), c(1, -1, 1)])]


def cylinder_faces(radius, half_len, axis='z', sides=16):
    """Prism with `sides` sides (<= 16 vertices per cap = UE3 FPoly limit). axis 'z' = upright pad, 'x' = ring hole."""
    m = (lambda u, v, w: (u, v, w)) if axis == 'z' else (lambda u, v, w: (w, u, v))
    pts = [(radius * math.cos(2 * math.pi * k / sides), radius * math.sin(2 * math.pi * k / sides)) for k in range(sides)]
    faces = []
    for k in range(sides):
        (u0, v0), (u1, v1) = pts[k], pts[(k + 1) % sides]
        a = math.pi * (2 * k + 1) / sides
        faces.append((m(round(math.cos(a), 6), round(math.sin(a), 6), 0),
                      [m(u0, v0, -half_len), m(u0, v0, half_len), m(u1, v1, half_len), m(u1, v1, -half_len)]))
    faces.append((m(0, 0, -1), [m(u, v, -half_len) for u, v in pts]))
    faces.append((m(0, 0, 1), [m(u, v, half_len) for u, v in pts]))
    return faces


def volume_actor(name, loc, faces, rot=(0, 0, 0)):
    arch = "TriggerVolume'Engine.Default__TriggerVolume'"
    carch = "BrushComponent'Engine.Default__TriggerVolume:BrushComponent0'"
    L = [f'      Begin Actor Class=TriggerVolume Name={name} Archetype={arch}',
         f'         Begin Brush Name=Model_{name}', '            Begin PolyList']
    L += _poly_lines(faces)
    L += ['            End PolyList', '         End Brush',
          f'         Begin Object Class=BrushComponent Name=BrushComponent0 ObjName=BrushComponent_{name} Archetype={carch}',
          f"            Brush=Model'Model_{name}'", '         End Object',
          f"         Brush=Model'Model_{name}'", f"         BrushComponent=BrushComponent'BrushComponent_{name}'",
          f"         CollisionComponent=BrushComponent'BrushComponent_{name}'", f"         Components(0)=BrushComponent'BrushComponent_{name}'",
          f'         Location={loc_txt(loc)}', f'         Rotation={rot_txt(rot)}',
          f'         Name="{name}"', f'         ObjectArchetype={arch}', '      End Actor']
    return '\n'.join(L)


def actors_t3d(cfg):
    acts = []
    marker_cls = cfg.get('marker_class', 'PathNode')
    for p in cfg['pads']:
        if p.get('marker_location') is not None:
            acts.append(marker_actor(marker_cls, p['marker'], p['marker_location'], p.get('marker_rotation', (0, 0, 0))))
        tv = p.get('trigger_volume')
        if tv:
            acts.append(volume_actor(p['trigger'], tv['center'], cylinder_faces(tv['radius'], tv['height'] / 2.0, 'z'),
                                     (0, tv.get('yaw', 0), 0)))
    for r in cfg['rings']:
        tv = r.get('trigger_volume')
        if tv:
            acts.append(volume_actor(r['trigger'], tv['center'], cylinder_faces(tv['radius'], tv['depth'] / 2.0, 'x'),
                                     tv.get('rotation', (0, 0, 0))))
    for fz in cfg.get('fail_triggers', []):
        v = fz.get('volume')
        if v:
            acts.append(volume_actor(fz['trigger'], v['location'], box_faces(*v['extent'])))
    return '\n'.join(['Begin Map', '   Begin Level'] + acts + ['   End Level', 'Begin Surface', 'End Surface', 'End Map', ''])


# ------------------------------------------------------------------------------------------------ logic
def build(cfg):
    rings, pads = cfg['rings'], cfg['pads']
    N, P = len(rings), len(pads)
    assert N >= 1 and P >= 1, 'need >= 1 ring and pad 0 (start)'
    assert pads[0].get('next_ring', 0) == 0, 'pad 0 must be the start (next_ring 0)'
    marker_cls = cfg.get('marker_class', 'PathNode')
    K = Kismet(cfg.get('name_base', 9000), cfg.get('sequence', 'Main_Sequence'))
    X0, Y0 = cfg.get('origin', (0, 0))
    hud = cfg.get('hud', {})

    # ---------- variables
    def var(cls, x, y, props=(), comment=None):
        return K.add(cls, x, y, props, comment)
    consts = {}

    def c_int(n):
        k = ('i', n)
        if k not in consts:
            consts[k] = var('SeqVar_Int', X0 - 600 + 60 * (len(consts) % 20), Y0 - 2600 + 60 * (len(consts) // 20), [f'IntValue={n}'])
        return consts[k]

    def c_float(f):
        k = ('f', f)
        if k not in consts:
            consts[k] = var('SeqVar_Float', X0 - 600 + 60 * (len(consts) % 20), Y0 - 2600 + 60 * (len(consts) // 20), [f'FloatValue={f:.6f}'])
        return consts[k]

    def c_str(s):
        k = ('s', s)
        if k not in consts:
            consts[k] = var('SeqVar_String', X0 - 600 + 60 * (len(consts) % 20), Y0 - 2600 + 60 * (len(consts) // 20), [f'StrValue={q(s)}'])
        return consts[k]

    def named(cls, name, x, y, init=None):
        props = [f'VarName={q(name)}']
        if init is not None:
            props.insert(0, init)
        return var(cls, x, y, props)
    v_next = named('SeqVar_Int', 'SR_NextRing', X0 + 400, Y0 - 400, 'IntValue=0')
    v_pad = named('SeqVar_Int', 'SR_Pad', X0 + 500, Y0 - 400, 'IntValue=0')
    v_reset = named('SeqVar_Int', 'SR_ResetRing', X0 + 600, Y0 - 400, 'IntValue=0')
    v_time = named('SeqVar_Float', 'SR_RunTime', X0 + 700, Y0 - 400, 'FloatValue=0.000000')
    v_tstr = named('SeqVar_String', 'SR_TimeStr', X0 + 800, Y0 - 400)
    v_rstr = named('SeqVar_String', 'SR_RingStr', X0 + 900, Y0 - 400)
    v_fstr = named('SeqVar_String', 'SR_FinishStr', X0 + 1000, Y0 - 400)
    v_car = named('SeqVar_Object', 'SR_Car', X0 + 1100, Y0 - 400)
    v_player = var('SeqVar_Player', X0 + 1200, Y0 - 400, ['bAllPlayers=True'])
    objlist = ','.join(f"{marker_cls}'{p['marker']}'" for p in pads)
    v_list = var('SeqVar_ObjectList', X0 + 1300, Y0 - 400, [f'ObjList=({objlist})', 'VarName="SR_PadMarkers"'])
    v_dest = var('SeqVar_Object', X0 + 1400, Y0 - 400)
    pb = cfg.get('best') or {}
    # personal best in tenths of a second (0 = none). Its VarName is the key MEP (BakkesMod map plugin) saves/loads.
    v_best = named('SeqVar_Int', pb.get('var', 'RingCourse_PB_Total'), X0 + 1600, Y0 - 400, 'IntValue=0')
    v_bstr = named('SeqVar_String', 'SR_BestStr', X0 + 1700, Y0 - 400)

    def set_int(target, value_var, x, y, comment=None):
        n = K.add('SeqAct_SetInt', x, y, [], comment)
        K.var(n, 'Value', value_var); K.var(n, 'Target', target)
        return n

    def cmp_int(a, b, x, y, comment=None):
        n = K.add('SeqCond_CompareInt', x, y, [], comment)
        K.var(n, 'A', a); K.var(n, 'B', b)
        return n

    def info(text, off, scale):
        return (f'DrawTextInfo=(MessageText={q(text)},MessageFontScale=(X={scale:.6f},Y={scale:.6f}),'
                f'MessageOffset=(X={off[0]:.6f},Y={off[1]:.6f}))')

    tmode = hud.get('target_mode', 'player')
    draw_targets = {'player': [v_player], 'none': [], 'car': [v_car], 'player+car': [v_player, v_car]}.get(tmode)
    if tmode == 'spawned':        # SeqEvent_PlayerSpawned instigator (stored in SR_PC)
        v_pc = named('SeqVar_Object', 'SR_PC', X0 + 1500, Y0 - 300)
        ps = K.add('SeqEvent_PlayerSpawned', X0, Y0 - 2600, ['MaxTriggerCount=0'], 'player spawned -> SR_PC (HUD target)')
        K.var(ps, 'Instigator', v_pc)
        draw_targets = [v_pc]
    assert draw_targets is not None, 'hud.target_mode: player | none | car | player+car | spawned'

    def draw(text, off, scale, seconds, x, y, string_var=None, comment=None):
        n = K.add('SeqAct_DrawText', x, y, [info(text, off, scale), f'DisplayTimeSeconds={seconds:.6f}'], comment)
        for tv in draw_targets:               # hud.target_mode: player (default) | none | car | spawned | player+car
            K.var(n, 'Target', tv)
        if string_var:
            K.var(n, 'String', string_var)
        return n

    # ---------- respawn routine
    RX, RY = X0 + 1200, Y0 - 1000
    r_entry = cmp_int(v_pad, c_int(P), RX, RY, 'RESPAWN: finished? -> start')
    r_pad0 = set_int(v_pad, c_int(0), RX + 250, RY - 150)
    r_ring = set_int(v_next, v_reset, RX + 500, RY, 'expect first ring after the pad')
    K.link(r_entry, 'A >= B', r_pad0, 'In'); K.link(r_pad0, 'Out', r_ring, 'In'); K.link(r_entry, 'A < B', r_ring, 'In')
    acc = K.add('SeqAct_AccessObjectList', RX + 750, RY, [], 'pad marker [SR_Pad]')
    K.var(acc, 'Object List', v_list); K.var(acc, 'Index', v_pad); K.var(acc, 'Output Object', v_dest)
    K.link(r_ring, 'Out', acc, 'At Index')
    mode = cfg.get('respawn_action', 'Teleport')
    last = None
    if mode in ('Teleport', 'Both'):
        tp = K.add('SeqAct_Teleport', RX + 1000, RY, ['bUpdateRotation=True'])
        K.var(tp, 'Target', v_player); K.var(tp, 'Destination', v_dest)
        K.link(acc, 'Out', tp, 'In'); last = tp
    if mode in ('SetCarTransform', 'Both'):
        sct = K.add('SeqAct_SetCarTransform_TA', RX + 1000, RY + 150)
        K.var(sct, 'Instigator', v_player); K.var(sct, 'Transform', v_dest)
        K.link(last or acc, 'Out', sct, 'Set'); last = sct
    if cfg.get('zero_velocity', True):
        # Actor.OnSetVelocity: Velocity = 0 and, for PHYS_RigidBody, SetRBLinearVelocity(0). Twice: right after the move
        # and one physics step later. Target = the car (CarSpawned/Touch instigator) and the player (in case of Controller->Pawn).
        sv1 = K.add('SeqAct_SetVelocity', RX + 1250, RY, [], 'stop the car')
        sv2 = K.add('SeqAct_SetVelocity', RX + 1500, RY, [], 'again after 0.1 s')
        for s in (sv1, sv2):
            K.var(s, 'Target', v_car); K.var(s, 'Target', v_player)
        K.link(last, 'Out', sv1, 'In'); K.link(sv1, 'Out', sv2, 'In', delay=0.1)
    # back at the start pad -> the run restarts: stop the timer, zero the time
    r_is0 = cmp_int(v_pad, c_int(0), RX + 750, RY + 300, 'at start -> new run')
    K.link(r_ring, 'Out', r_is0, 'In')
    timer = K.add('SeqAct_Timer', RX + 1000, RY + 300, [], 'run timer')
    K.var(timer, 'Time', v_time)
    zero_d = K.add('SeqAct_Delay', RX + 1000, RY + 450, ['Duration=0.050000'])
    zero_t = K.add('SeqAct_SetFloat', RX + 1250, RY + 450)
    K.var(zero_t, 'Value', c_float(0.0)); K.var(zero_t, 'Target', v_time)
    K.link(r_is0, 'A == B', timer, 'Stop'); K.link(r_is0, 'A == B', zero_d, 'Start'); K.link(zero_d, 'Finished', zero_t, 'In')
    RESPAWN = (r_entry, 'In')

    # ---------- next-ring highlight (optional)
    HL = None
    hl = cfg.get('highlight') or {}
    if hl.get('enabled') and hl.get('material'):
        HX, HY = X0 + 1200, Y0 - 1700
        mref = lambda m: m if "'" in m else f"{hl.get('material_class', 'MaterialInstanceConstant')}'{m}'"   # "Class'Pkg.Path'" or bare path
        actor_cls = hl.get('actor_class', 'InterpActor')
        ring_vars = [var('SeqVar_Object', HX + 60 * (i % 20), HY - 300 - 60 * (i // 20), [f"ObjValue={actor_cls}'{r['actor']}'"]) for i, r in enumerate(rings)]
        groups = {}
        for i, r in enumerate(rings):
            groups.setdefault(r.get('material') or hl.get('normal_material'), []).append(i)
        prev = None; first = None
        for gi, (mat, idxs) in enumerate(sorted(groups.items(), key=lambda kv: str(kv[0]))):
            if not mat:
                continue
            n = K.add('SeqAct_SetMaterial', HX + 250 * gi, HY, [f"NewMaterial={mref(mat)}",
                                                                'MaterialIndex=%d' % hl.get('material_index', 0)], 'normal material')
            for i in idxs:
                K.var(n, 'Target', ring_vars[i])
            if prev:
                K.link(prev, 'Out', n, 'In')
            else:
                first = n
            prev = n
        v_hli = var('SeqVar_Int', HX + 250 * len(groups) + 100, HY + 200, ['IntValue=1'])
        plus1 = K.add('SeqAct_AddInt', HX + 250 * len(groups), HY)
        K.var(plus1, 'A', v_next); K.var(plus1, 'B', c_int(1)); K.var(plus1, 'IntResult', v_hli)
        if prev:
            K.link(prev, 'Out', plus1, 'In')
        sw = K.add('SeqAct_Switch', HX + 250 * len(groups) + 250, HY, [f'LinkCount={N}', 'IncrementAmount=0'], 'Link k = ring k', n_out=N)
        K.var(sw, 'Index', v_hli)
        K.link(plus1, 'Out', sw, 'In')
        for i in range(N):
            n = K.add('SeqAct_SetMaterial', HX + 250 * len(groups) + 500, HY + 120 * i,
                      [f"NewMaterial={mref(hl['material'])}",
                       'MaterialIndex=%d' % hl.get('material_index', 0)])
            K.var(n, 'Target', ring_vars[i])
            K.link(sw, i, n, 'In')
        HL = ((first or plus1), 'In')
        K.link(r_ring, 'Out', *HL)

    # ---------- optional timeout (default off)
    tmo = None
    to = cfg.get('timeout') or {}
    if to.get('enabled'):
        v_tmo = named('SeqVar_Float', 'SR_TimeoutS', X0 + 1500, Y0 - 400, f"FloatValue={float(to.get('default_s', 10)):.6f}")
        tmo = K.add('SeqAct_Delay', X0 + 900, Y0 - 1300, ['bStartWillRestart=True'], 'timeout -> respawn')
        K.var(tmo, 'Duration', v_tmo)
        K.link(tmo, 'Finished', *RESPAWN)
        K.link(r_ring, 'Out', tmo, 'Stop')

    # ---------- texts
    th = hud.get
    missed = draw(th('missed_text', 'MISSED RING'), th('missed_offset', [-200, -60]), th('big_scale', 3.0), 1.5, X0 + 600, Y0 - 1300)
    fin_delay = K.add('SeqAct_Delay', X0 + 2000, Y0 - 1300, ['Duration=0.250000'], 'wait for the last HUD tick')
    fin_copy = K.add('SeqAct_SetString', X0 + 2250, Y0 - 1300)
    K.var(fin_copy, 'Value', v_tstr); K.var(fin_copy, 'Target', v_fstr)
    fin_text = draw(th('finish_label', 'FINISHED  '), th('finish_offset', [-250, -60]), th('big_scale', 3.0),
                    float(th('finish_seconds', 8.0)), X0 + 2500, Y0 - 1300, v_fstr)
    K.link(fin_delay, 'Finished', fin_copy, 'In'); K.link(fin_copy, 'Out', fin_text, 'Show')
    # ---------- personal best: final time in tenths -> best if none yet or faster
    v_fin10f = var('SeqVar_Float', X0 + 2250, Y0 - 1450); v_fin10 = var('SeqVar_Int', X0 + 2350, Y0 - 1450)
    pm = K.add('SeqAct_MultiplyFloat', X0 + 2250, Y0 - 1600, [], 'personal best')
    K.var(pm, 'A', v_time); K.var(pm, 'B', c_float(10.0)); K.var(pm, 'FloatResult', v_fin10f)
    pc = K.add('SeqAct_CastToInt', X0 + 2500, Y0 - 1600, ['bTruncate=True'])
    K.var(pc, 'Int', v_fin10f); K.var(pc, 'Result', v_fin10)
    K.link(fin_delay, 'Finished', pm, 'In'); K.link(pm, 'Out', pc, 'In')
    none_yet = cmp_int(v_best, c_int(0), X0 + 2750, Y0 - 1600, 'no best yet?')
    faster = cmp_int(v_fin10, v_best, X0 + 3000, Y0 - 1500, 'faster?')
    K.link(pc, 'Out', none_yet, 'In'); K.link(none_yet, 'A > B', faster, 'In')
    set_best = set_int(v_best, v_fin10, X0 + 3250, Y0 - 1600, 'new best')
    K.link(none_yet, 'A == B', set_best, 'In'); K.link(faster, 'A < B', set_best, 'In')
    nb = draw(th('newbest_text', 'NEW BEST!'), th('newbest_offset', [-160, -10]), th('big_scale', 3.0), 4.0, X0 + 3500, Y0 - 1600)
    K.link(set_best, 'Out', nb, 'Show')
    if pb.get('mep', True):
        # MEP protocol, copied from a published community ring map: put "savedata <vars> <map>" / "loaddata <map>" into the String
        # variable named 'mepcommand', then fire a SetString reading it; the plugin fires remote event 'MEPLoaded' at load.
        # Without that BakkesMod plugin these nodes do nothing (the best then lasts for the session only).
        v_mep = named('SeqVar_String', 'mepcommand', X0 + 3750, Y0 - 1750)
        mapn = pb.get('map_name', 'RingCourse')

        def mep(cmd, x, y, src):
            cv = K.add('SeqAct_ConvertToString', x, y, ['bIncludeVarComment=False', 'VarSeparator=""'], cmd.split()[0])
            v_cmd = var('SeqVar_String', x, y + 150)
            K.var(cv, 'Inputs', c_str(cmd)); K.var(cv, 'Output', v_cmd)
            st = K.add('SeqAct_SetString', x + 250, y); K.var(st, 'Value', v_cmd); K.var(st, 'Target', v_mep)
            poke = K.add('SeqAct_SetString', x + 500, y, [], 'MEP reads mepcommand'); K.var(poke, 'Value', v_mep)
            K.link(cv, 'Out', st, 'In'); K.link(st, 'Out', poke, 'In')
            K.link(*src, cv, 'In')
        mep(f"savedata {pb.get('var', 'RingCourse_PB_Total')} {mapn}", X0 + 3750, Y0 - 1600, (set_best, 'Out'))
        ev = K.add('SeqEvent_RemoteEvent', X0 + 3500, Y0 - 1900, ['EventName="MEPLoaded"', 'MaxTriggerCount=0'], 'MEP plugin present')
        mep(f'loaddata {mapn}', X0 + 3750, Y0 - 1900, (ev, 'Out'))

    # ---------- rings
    for i, r in enumerate(rings):
        y = Y0 + i * 260
        ev = K.add('SeqEvent_Touch', X0, y, [f"Originator=TriggerVolume'{r['trigger']}'", 'MaxTriggerCount=0',
                                            f"ReTriggerDelay={float(cfg.get('retrigger_delay', 0.5)):.6f}"], f"ring {r.get('id', i + 1)}")
        K.var(ev, 'Instigator', v_car)
        c = cmp_int(v_next, c_int(i), X0 + 250, y)
        K.link(ev, 'Touched', c, 'In')
        s = set_int(v_next, c_int(i + 1), X0 + 500, y)
        K.link(c, 'A == B', s, 'In')
        K.link(c, 'A < B', missed, 'Show'); K.link(c, 'A < B', *RESPAWN)
        if HL:
            K.link(s, 'Out', *HL)
        if i == 0:
            K.link(s, 'Out', timer, 'Start')
        if tmo and i < N - 1:
            secs = float(rings[i + 1].get('timeout_s') or to.get('default_s', 10))
            st = K.add('SeqAct_SetFloat', X0 + 750, y + 100)
            K.var(st, 'Value', c_float(secs)); K.var(st, 'Target', v_tmo)
            K.link(s, 'Out', st, 'In'); K.link(st, 'Out', tmo, 'Start')
        if i == N - 1:
            fp = set_int(v_pad, c_int(P), X0 + 750, y, 'finished')
            fr = set_int(v_reset, c_int(0), X0 + 1000, y)
            K.link(s, 'Out', fp, 'In'); K.link(fp, 'Out', fr, 'In')
            K.link(s, 'Out', timer, 'Stop'); K.link(s, 'Out', fin_delay, 'Start')
            if tmo:
                K.link(s, 'Out', tmo, 'Stop')

    # ---------- pads (pad 0 = start, reached by default)
    PX = X0 + 1600
    for j, p in enumerate(pads):
        if j == 0 or not p.get('trigger'):
            continue
        y = Y0 + j * 300
        nr = int(p['next_ring'])
        ev = K.add('SeqEvent_Touch', PX, y, [f"Originator=TriggerVolume'{p['trigger']}'", 'MaxTriggerCount=0',
                                            'ReTriggerDelay=1.000000'], f"pad {p.get('id', j)}")
        K.var(ev, 'Instigator', v_car)
        c1 = cmp_int(v_pad, c_int(j - 1), PX + 250, y, 'next pad?')
        K.link(ev, 'Touched', c1, 'In', delay=0.1)
        c2 = cmp_int(v_next, c_int(nr), PX + 500, y, 'rings before it passed?')
        K.link(c1, 'A == B', c2, 'In')
        sp = set_int(v_pad, c_int(j), PX + 750, y)
        sr = set_int(v_reset, c_int(nr), PX + 1000, y)
        K.link(c2, 'A >= B', sp, 'In'); K.link(sp, 'Out', sr, 'In')
        # A < B (rings before the pad not done yet): ignore - flying over a checkpoint island early must not fail the run
        txt = draw(th('checkpoint_label', 'CHECKPOINT %d') % j, th('checkpoint_offset', [-220, -60]), th('big_scale', 3.0),
                   float(th('checkpoint_seconds', 2.0)), PX + 1250, y)
        K.link(sr, 'Out', txt, 'Show')

    # ---------- fail triggers
    for j, fz in enumerate(cfg.get('fail_triggers', [])):
        ev = K.add('SeqEvent_Touch', X0 + 600, Y0 - 1600 - j * 200, [f"Originator=TriggerVolume'{fz['trigger']}'", 'MaxTriggerCount=0',
                                                                       f"ReTriggerDelay={float(fz.get('retrigger_delay', 1.0)):.6f}"], 'fail plane')
        K.var(ev, 'Instigator', v_car)
        K.link(ev, 'Touched', *RESPAWN)

    # ---------- car spawned (map start, demolition, freeplay reset) -> remember car, respawn at the last pad
    sp_ev = K.add('SeqEvent_CarSpawned_TA', X0, Y0 - 2000, ['MaxTriggerCount=0'], 'car spawned -> last pad')
    K.var(sp_ev, 'Instigator', v_car)
    K.link(sp_ev, 'Out', *RESPAWN, delay=float(cfg.get('spawn_delay', 0.1)))

    # ---------- start-once gate: HUD loop + button polls start at level load or first car spawn, whichever comes first
    lvl = K.add('SeqEvent_LevelLoaded', X0, Y0 - 2300, ['MaxTriggerCount=1'])
    once = K.add('SeqAct_Gate', X0 + 250, Y0 - 2300, ['AutoCloseCount=1'], 'start loops once')
    if hud.get('start_from', 'both') in ('both', 'level'):
        K.link(lvl, 'Loaded and Visible', once, 'In')
    if hud.get('start_from', 'both') in ('both', 'car'):      # 'car': loops inherit the CarSpawned chain (car instigator)
        K.link(sp_ev, 'Out', once, 'In')
    START = (once, 'Out')

    # ---------- reset buttons (edge detect: wait for release)
    rb = cfg.get('reset_buttons', [])
    for k, b in enumerate(rb):
        action = b['action']; poll = float(b.get('poll', 0.02)); dly = float(b.get('delay', 0.0))
        y = Y0 - 2000 + k * 150
        down = K.add('SeqAct_IsActionPressed_TA', X0 + 600, y, [f'ActionName="{action}"'], f'{action} pressed?')
        up = K.add('SeqAct_IsActionPressed_TA', X0 + 900, y, [f'ActionName="{action}"'], 'wait for release')
        K.var(down, 'Instigator', v_player); K.var(up, 'Instigator', v_player)
        K.link(*START, down, 'Check')
        K.link(down, 'False', down, 'Check', delay=poll)
        K.link(down, 'True', up, 'Check', delay=poll)
        K.link(up, 'True', up, 'Check', delay=poll)
        K.link(up, 'False', down, 'Check', delay=poll)
        if dly > 0:   # e.g. freeplay "reset ball": let the game move ball/car first, then put the car back on the pad
            d = K.add('SeqAct_Delay', X0 + 1200, y, [f'Duration={dly:.6f}'])
            K.link(down, 'True', d, 'Start'); K.link(d, 'Finished', *RESPAWN)
        else:
            K.link(down, 'True', *RESPAWN)

    # ---------- HUD: time "m:ss.t" + "RING x / N", from level load
    HX, HY = X0 + 3000, Y0 - 400
    tick_s = float(th('tick', 0.1))
    tick = K.add('SeqAct_Delay', HX, HY, [f'Duration={tick_s:.6f}'], 'HUD tick')
    K.link(*START, tick, 'Start'); K.link(tick, 'Finished', tick, 'Start')
    tmp = []

    def tvar(cls, nm):
        tmp.append(var(cls, HX + 250 + 80 * len(tmp), HY + 300 + 150 * (len(tmp) // 12), [f'VarName={q(nm)}']))
        return tmp[-1]
    conv_props = ['bIncludeVarComment=False', 'VarSeparator=""']
    col = [0]

    def node(cls, extra=(), comment=None, dy=0):
        col[0] += 1
        return K.add(cls, HX + 250 * col[0], HY + dy, list(extra), comment)

    def fmt(src, out_str, after, tag):
        """int tenths `src` -> "m:ss.t" in out_str. after = list of (node, output) that start it. Returns its 2 ends."""
        mf, sf = tvar('SeqVar_Float', f'SR_{tag}Minf'), tvar('SeqVar_Float', f'SR_{tag}Secf')
        m, m600, rem, sec, s10, ten = (tvar('SeqVar_Int', f'SR_{tag}{n}') for n in ('Min', 'M600', 'Rem', 'Sec', 'S10', 'Tenth'))
        seq = []

        def op(cls, a, b, res, extra=()):
            n = node(cls, extra)
            K.var(n, 'A', a)
            if b is not None:
                K.var(n, 'B', b)
            K.var(n, res[0], res[1]); seq.append(n); return n

        def cast(src_f, dst_i):
            n = node('SeqAct_CastToInt', ['bTruncate=True']); K.var(n, 'Int', src_f); K.var(n, 'Result', dst_i); seq.append(n)
        op('SeqAct_DivideInt', src, c_int(600), ('FloatResult', mf)); cast(mf, m)
        op('SeqAct_MultiplyInt', m, c_int(600), ('IntResult', m600))
        op('SeqAct_SubtractInt', src, m600, ('IntResult', rem))
        op('SeqAct_DivideInt', rem, c_int(10), ('FloatResult', sf)); cast(sf, sec)
        op('SeqAct_MultiplyInt', sec, c_int(10), ('IntResult', s10))
        op('SeqAct_SubtractInt', rem, s10, ('IntResult', ten))
        for n0, o0 in after:
            K.link(n0, o0, seq[0], 'In')
        for x, y in zip(seq, seq[1:]):
            K.link(x, 'Out', y, 'In')
        lz = cmp_int(sec, c_int(10), HX + 250 * (col[0] + 1), HY, 'leading zero?'); col[0] += 1
        K.link(seq[-1], 'Out', lz, 'In')
        cz = node('SeqAct_ConvertToString', conv_props, 'm:0s.t', -120)
        cn = K.add('SeqAct_ConvertToString', HX + 250 * col[0], HY + 120, conv_props, 'm:ss.t')
        for cv, sep in ((cz, ':0'), (cn, ':')):
            for vv in (m, c_str(sep), sec, c_str('.'), ten):
                K.var(cv, 'Inputs', vv)
            K.var(cv, 'Output', out_str)
        K.link(lz, 'A < B', cz, 'In'); K.link(lz, 'A >= B', cn, 'In')
        return [(cz, 'Out'), (cn, 'Out')]

    # TIME: float seconds -> int tenths -> text
    t10f, t10 = tvar('SeqVar_Float', 'SR_T10f'), tvar('SeqVar_Int', 'SR_T10')
    mul = node('SeqAct_MultiplyFloat'); K.var(mul, 'A', v_time); K.var(mul, 'B', c_float(10.0)); K.var(mul, 'FloatResult', t10f)
    K.link(tick, 'Finished', mul, 'In')
    ct = node('SeqAct_CastToInt', ['bTruncate=True']); K.var(ct, 'Int', t10f); K.var(ct, 'Result', t10); K.link(mul, 'Out', ct, 'In')
    ends = fmt(t10, v_tstr, [(ct, 'Out')], 'T')
    # BEST: "-:--.-" until there is one
    has = cmp_int(v_best, c_int(0), HX + 250 * (col[0] + 1), HY, 'best set?'); col[0] += 1
    for n0, o0 in ends:
        K.link(n0, o0, has, 'In')
    nob = node('SeqAct_SetString', [], 'no best yet', 200); K.var(nob, 'Value', c_str(th('best_none', '-:--.-'))); K.var(nob, 'Target', v_bstr)
    K.link(has, 'A == B', nob, 'In')
    bends = fmt(v_best, v_bstr, [(has, 'A > B')], 'B') + [(nob, 'Out')]
    cr = node('SeqAct_ConvertToString', conv_props, 'ring counter')
    K.var(cr, 'Inputs', v_next); K.var(cr, 'Inputs', c_str(f' / {N}')); K.var(cr, 'Output', v_rstr)
    for n0, o0 in bends:
        K.link(n0, o0, cr, 'In')
    chain = [None] * (col[0] - 4)      # keeps the layout code below working
    # Show pattern (hud.style):
    #   'simple' (default since the RL probe): ONE Show node per line, fired every tick, DisplayTimeSeconds = hud.life_s
    #            (slightly > tick, so the entry expires by itself; no Hide, no Switch)
    #   'switch': two Show nodes alternated by a looping Switch, each living life_ticks*tick (+ optional Hide via hud.hide)
    style = th('style', 'simple')
    lines = [(th('time_label', 'TIME  '), th('time_offset', [-150, -220]), v_tstr),
             (th('best_label', 'BEST  '), th('best_offset', [th('time_offset', [-150, -220])[0], th('time_offset', [-150, -220])[1] + 50]), v_bstr),
             (th('ring_label', 'RING  '), th('ring_offset', [-150, -170]), v_rstr)]
    bx = HX + 250 * (len(chain) + 5)
    if style == 'simple':
        life = float(th('life_s', tick_s + 0.01))   # ~1 frame overlap/gap at most
        for li, (label, off, sv) in enumerate(lines):
            show = draw(label, off, th('scale', 2.0), life, bx, HY - 300 + li * 300, sv)
            K.link(cr, 'Out', show, 'Show')
    else:
        flip = var('SeqVar_Int', HX + 250 * (len(chain) + 4), HY + 200, ['IntValue=1', f'VarName={q(th("flip_var", "SR_HudFlip"))}'])
        sw = K.add('SeqAct_Switch', HX + 250 * (len(chain) + 4), HY, ['LinkCount=2', 'IncrementAmount=1', 'bLooping=True'],
                   'alternate the two Show nodes', n_out=2)
        K.var(sw, 'Index', flip)
        K.link(cr, 'Out', sw, 'In')
        life = float(th('life_ticks', 1.8)) * tick_s
        for li, (label, off, sv) in enumerate(lines):
            for k in range(2):
                show = draw(label, off, th('scale', 2.0), life, bx + 250, HY - 300 + li * 450 + k * 150, sv)
                K.link(sw, k, show, 'Show')
            if th('hide', True):
                # Hide first (tick start), Show at the end of the chain: a Hide fired with/after its Show removes the NEW entry
                hide = draw(label, off, th('scale', 2.0), 0.01, bx, HY - 300 + li * 450, None, 'remove oldest entry at this offset')
                K.link(tick, 'Finished', hide, 'Hide')
    return K.text(), actors_t3d(cfg), K


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('json', help='config JSON (course_to_kismet_v2.py output or example_course_v2.json)')
    ap.add_argument('--out', help='output prefix (default: next to the JSON)')
    a = ap.parse_args()
    cfg = json.load(open(a.json, encoding='utf-8'))
    prefix = a.out or os.path.splitext(os.path.abspath(a.json))[0]
    os.makedirs(os.path.dirname(os.path.abspath(prefix)), exist_ok=True)
    kis, level, K = build(cfg)
    open(prefix + '_kismet.t3d', 'w', encoding='latin-1', newline='').write(kis)
    open(prefix + '_actors.t3d', 'w', encoding='latin-1').write(level)
    print(f'wrote {prefix}_kismet.t3d ({len(K.objs)} sequence objects) and {prefix}_actors.t3d')
