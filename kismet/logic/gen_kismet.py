"""Generate Kismet (UE3 sequence clipboard text) for a ring / checkpoint course, from a JSON description.

Outputs (next to --out prefix):
  <prefix>_kismet.t3d   Kismet clipboard text: a flat list of "Begin Object Class=Seq... End Object" blocks, exactly the format
                        UnrealKismet's Copy (Ctrl+C) produces and its Paste (Ctrl+V / context "Paste Here") consumes
                        (USequenceExporterT3D / USequenceFactory, "Unreal sequence text"). Put it on the clipboard and paste it
                        INTO the Kismet window (see kismet_paste.ps1). It is NOT a level T3D: MAP IMPORTADD / EDIT PASTE in the
                        level viewport ignore Seq objects.
  <prefix>_actors.t3d   Level T3D (MAP IMPORTADD / udk.ps1 -Import): respawn marker actors (PathNode by default) and optional
                        TriggerVolume boxes. Import this FIRST: the Kismet text references these actors by name.

Logic generated (all data-driven):
  * Checkpoints, in order only: SR_NextCP (Int, starts 0). Touch of checkpoint i -> Compare Int (SR_NextCP == i) -> Set SR_NextCP = i+1.
    Touching a ring out of order does nothing.
  * Respawn ("go back to the last checkpoint"): Access ObjectList "At Index" (list = [start, respawn_0 .. respawn_N-1],
    index = SR_NextCP) -> Teleport (Target = Player var = the local car, Destination = list entry).
    Pattern learned from the reference ring map (object list of PathNodes + Teleport with a Player variable).
  * Fail: every fail TriggerVolume Touch -> respawn. Optional timeout: Delay (restarted at every checkpoint) -> respawn.
  * Reset button: Car Spawned -> Gate(once) -> Is Action Pressed (poll, 0.05 s self-loop on False) -> respawn,
    then wait for release (second Is Action Pressed) before polling again (edge detection, same as the reference map).
  * Timer: SeqAct_Timer Start when checkpoint 0 is reached, Stop when the last one is reached. While running, a 0.1 s Delay
    loop converts the time to a string and shows it with Draw Text (one Hide + one Show per tick, same MessageOffset, so the
    HUD keeps exactly one entry). On finish: final time with Draw Text, and SR_NextCP is reset to 0 (course can be re-run).

Usage:  python -I gen_kismet.py course.json --out out/course
JSON: see example_course.json (all keys documented there).
"""
import argparse, json, os

# ---------------------------------------------------------------------------------------------------------------
# Class table: port order (InputLinks / OutputLinks / VariableLinks) exactly as in the class defaults
# (Development/Src/Engine/Classes/*.uc, TAGame/Classes/*.uc) and ObjInstanceVersion as stored by UDK in a real map
# (a published community ring map). Port indices in links refer to these lists.
# ---------------------------------------------------------------------------------------------------------------
CLASSES = {
    #  class                       pkg       ver  inputs                                   outputs                                   variables
    'SeqEvent_Touch':           ('Engine', 2, [],                                      ['Touched', 'UnTouched', 'Empty'],        ['Instigator']),
    'SeqEvent_CarSpawned_TA':   ('TAGame', 1, [],                                      ['Out'],                                  ['Instigator']),
    'SeqEvent_LevelLoaded':     ('Engine', 3, [],                                      ['Loaded and Visible', 'Beginning of Level', 'Level Reset'], []),
    'SeqCond_CompareInt':       ('Engine', 1, ['In'],                                  ['A <= B', 'A > B', 'A == B', 'A < B', 'A >= B'], ['A', 'B']),
    'SeqAct_SetInt':            ('Engine', 2, ['In'],                                  ['Out'],                                  ['Value', 'Target']),
    'SeqAct_AccessObjectList':  ('Engine', 1, ['Random', 'First', 'Last', 'At Index'], ['Out'],                                  ['Object List', 'Index', 'Output Object']),
    'SeqAct_Teleport':          ('Engine', 2, ['In'],                                  ['Out'],                                  ['Target', 'Destination', 'Teleport Volumes']),
    'SeqAct_SetCarTransform_TA': ('TAGame', 1, ['Set'],                                ['Out'],                                  ['Instigator', 'Transform']),
    'SeqAct_IsActionPressed_TA': ('TAGame', 1, ['Check'],                              ['True', 'False'],                        ['Instigator']),
    'SeqAct_Gate':              ('Engine', 1, ['In', 'Open', 'Close', 'Toggle'],       ['Out'],                                  []),
    'SeqAct_Delay':             ('Engine', 1, ['Start', 'Stop', 'Pause'],              ['Finished', 'Aborted'],                  ['Duration']),
    'SeqAct_Timer':             ('Engine', 1, ['Start', 'Stop'],                       ['Out'],                                  ['Time']),
    'SeqAct_ConvertToString':   ('Engine', 2, ['In'],                                  ['Out'],                                  ['Inputs', 'Output']),
    'SeqAct_DrawText':          ('Engine', 3, ['Show', 'Hide'],                        ['Out'],                                  ['Target', 'String']),
    # variables (no ports)
    'SeqVar_Int':               ('Engine', 1, None, None, None),
    'SeqVar_Float':             ('Engine', 1, None, None, None),
    'SeqVar_String':            ('Engine', 1, None, None, None),
    'SeqVar_Object':            ('Engine', 1, None, None, None),
    'SeqVar_ObjectList':        ('Engine', 1, None, None, None),
    'SeqVar_Player':            ('Engine', 1, None, None, None),
}


def q(s):
    """UE3 T3D string literal."""
    return '"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'


class Kismet:
    """Collects sequence objects and their links, then writes clipboard text."""

    def __init__(self, name_base=9000, parent='Main_Sequence'):
        self.objs = []          # dicts: cls, name, props(list[str]), x, y, out{idx:[(name,in_idx,delay)]}, var{idx:[name]}
        self.by_name = {}
        self.counter = name_base  # high suffix -> no clash with objects already in Main_Sequence
        self.parent = parent

    def add(self, cls, x, y, props=(), comment=None):
        assert cls in CLASSES, cls
        name = f'{cls}_{self.counter}'; self.counter += 1
        o = dict(cls=cls, name=name, props=list(props), x=int(x), y=int(y), out={}, var={}, delay={})
        if comment:
            o['props'].append(f'ObjComment={q(comment)}')
        self.objs.append(o); self.by_name[name] = o
        return name

    def link(self, src, out_port, dst, in_port, delay=0.0):
        """Output port (name or index) of src -> input port of dst. delay = ActivateDelay of that output link."""
        so, do = self.by_name[src], self.by_name[dst]
        oi = out_port if isinstance(out_port, int) else CLASSES[so['cls']][3].index(out_port)
        ii = in_port if isinstance(in_port, int) else CLASSES[do['cls']][2].index(in_port)
        so['out'].setdefault(oi, []).append((dst, ii))
        if delay:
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
                # Only the fields we need; every other struct field keeps the class default (Kismet's own export does the same).
                for i in sorted(set(o['out']) | set(o['delay'])):
                    links = ','.join(f"(LinkedOp={self.ref(n)},InputLinkIdx={ii})" for n, ii in o['out'].get(i, []))
                    extra = f",ActivateDelay={o['delay'][i]:.6f}" if i in o['delay'] else ''
                    L.append(f'   OutputLinks({i})=(Links=({links}),LinkDesc={q(outs[i])}{extra})')
                for i in sorted(o['var']):
                    lv = ','.join(self.ref(n) for n in o['var'][i])
                    L.append(f'   VariableLinks({i})=(LinkedVariables=({lv}),LinkDesc={q(vars_[i])})')
            L += [f'   ObjInstanceVersion={ver}', f"   ParentSequence=Sequence'{self.parent}'",
                  f'   ObjPosX={o["x"]}', f'   ObjPosY={o["y"]}', f'   Name={q(o["name"])}',
                  f"   ObjectArchetype={cls}'{pkg}.Default__{cls}'", 'End Object']
        return '\r\n'.join(L) + '\r\n'


# ---------------------------------------------------------------------------------------------------------------
# Level actors (respawn markers, optional trigger volumes)
# ---------------------------------------------------------------------------------------------------------------
def box_polys(hx, hy, hz):
    faces = [((-1, 0, 0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)]),
             ((1, 0, 0), [(hx, hy, -hz), (hx, hy, hz), (hx, -hy, hz), (hx, -hy, -hz)]),
             ((0, -1, 0), [(hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz), (-hx, -hy, -hz)]),
             ((0, 1, 0), [(-hx, hy, -hz), (-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz)]),
             ((0, 0, -1), [(-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz), (hx, -hy, -hz)]),
             ((0, 0, 1), [(-hx, hy, hz), (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz)])]
    f = lambda v: ','.join(f'{c:+013.6f}' for c in v)
    out = []
    for n, vs in faces:
        tu = (0, 1, 0) if n[0] else (1, 0, 0); tv = (0, 1, 0) if n[2] else (0, 0, -1)
        out += ['               Begin Polygon', f'                  Origin   {f(vs[0])}', f'                  Normal   {f(n)}',
                f'                  TextureU {f(tu)}', f'                  TextureV {f(tv)}']
        out += [f'                  Vertex   {f(v)}' for v in vs] + ['               End Polygon']
    return out


def rot_txt(r):
    r = list(r) + [0] * (3 - len(r))
    return f'(Pitch={int(r[0])},Yaw={int(r[1])},Roll={int(r[2])})'


def loc_txt(l):
    return f'(X={l[0]:.6f},Y={l[1]:.6f},Z={l[2]:.6f})'


def marker_actor(cls, name, loc, rot):
    arch = f"{cls}'Engine.Default__{cls}'"
    return '\n'.join([f'      Begin Actor Class={cls} Name={name} Archetype={arch}', f'         Location={loc_txt(loc)}',
                      f'         Rotation={rot_txt(rot)}', f'         Name="{name}"', f'         ObjectArchetype={arch}', '      End Actor'])


def trigger_volume(name, loc, extent, yaw=0):
    arch = "TriggerVolume'Engine.Default__TriggerVolume'"
    carch = "BrushComponent'Engine.Default__TriggerVolume:BrushComponent0'"
    L = [f'      Begin Actor Class=TriggerVolume Name={name} Archetype={arch}',
         f'         Begin Brush Name=Model_{name}', '            Begin PolyList']
    L += box_polys(*extent)
    L += ['            End PolyList', '         End Brush',
          f'         Begin Object Class=BrushComponent Name=BrushComponent0 ObjName=BrushComponent_{name} Archetype={carch}',
          f"            Brush=Model'Model_{name}'", '         End Object',
          f"         Brush=Model'Model_{name}'", f"         BrushComponent=BrushComponent'BrushComponent_{name}'",
          f"         CollisionComponent=BrushComponent'BrushComponent_{name}'", f"         Components(0)=BrushComponent'BrushComponent_{name}'",
          f'         Location={loc_txt(loc)}', f'         Rotation=(Pitch=0,Yaw={int(yaw)},Roll=0)',
          f'         Name="{name}"', f'         ObjectArchetype={arch}', '      End Actor']
    return '\n'.join(L)


# ---------------------------------------------------------------------------------------------------------------
# Course logic
# ---------------------------------------------------------------------------------------------------------------
def build(cfg):
    cps = cfg['checkpoints']
    N = len(cps)
    assert N >= 1, 'need at least one checkpoint'
    marker_cls = cfg.get('marker_class', 'PathNode')
    K = Kismet(cfg.get('name_base', 9000), cfg.get('sequence', 'Main_Sequence'))
    X0, Y0 = cfg.get('origin', (0, 0))           # Kismet canvas origin for the whole block

    # --- shared variables ---
    v_cp = K.add('SeqVar_Int', X0 + 400, Y0 - 300, ['IntValue=0', 'VarName="SR_NextCP"'], 'next checkpoint index')
    v_player = K.add('SeqVar_Player', X0 + 1400, Y0 - 300, ['bAllPlayers=True'])
    markers = [cfg['start']['marker']] + [c['marker'] for c in cps]
    objlist = ','.join(f"{marker_cls}'{m}'" for m in markers)
    v_list = K.add('SeqVar_ObjectList', X0 + 1200, Y0 - 300, [f'ObjList=({objlist})', 'VarName="SR_Respawns"'])
    v_target = K.add('SeqVar_Object', X0 + 1300, Y0 - 300)
    consts = {}

    def const_int(i, x, y):
        if i not in consts:
            consts[i] = K.add('SeqVar_Int', x, y, [f'IntValue={i}'])
        return consts[i]

    # --- respawn block: AccessObjectList(At Index) -> Teleport / Set Car Transform ---
    acc = K.add('SeqAct_AccessObjectList', X0 + 1200, Y0 - 600, comment='respawn: last checkpoint')
    K.var(acc, 'Object List', v_list); K.var(acc, 'Index', v_cp); K.var(acc, 'Output Object', v_target)
    mode = cfg.get('respawn_action', 'Teleport')
    if mode in ('Teleport', 'Both'):
        tp = K.add('SeqAct_Teleport', X0 + 1500, Y0 - 600, ['bUpdateRotation=True'])
        K.var(tp, 'Target', v_player); K.var(tp, 'Destination', v_target)
        K.link(acc, 'Out', tp, 'In')
    if mode in ('SetCarTransform', 'Both'):
        sct = K.add('SeqAct_SetCarTransform_TA', X0 + 1500, Y0 - 450)
        K.var(sct, 'Instigator', v_player); K.var(sct, 'Transform', v_target)
        K.link(acc, 'Out', sct, 'Set')
    RESPAWN = (acc, 'At Index')

    # --- timer + HUD ---
    timer = K.add('SeqAct_Timer', X0 + 2200, Y0 + 200, comment='run timer')
    v_time = K.add('SeqVar_Float', X0 + 2200, Y0 + 400, ['FloatValue=0.000000', 'VarName="SR_RunTime"'])
    K.var(timer, 'Time', v_time)
    hud = cfg.get('hud', {})
    off = hud.get('offset', [0, -300]); scale = hud.get('scale', 2.0)
    info = lambda txt, o: (f'DrawTextInfo=(MessageText={q(txt)},MessageFontScale=(X={scale:.6f},Y={scale:.6f}),'
                           f'MessageOffset=(X={o[0]:.6f},Y={o[1]:.6f}),MessageColor=(B=255,G=255,R=255,A=255))')
    v_str = K.add('SeqVar_String', X0 + 2700, Y0 + 400)
    tick = K.add('SeqAct_Delay', X0 + 2200, Y0 + 600, [f"Duration={hud.get('tick', 0.1):.6f}"], 'HUD tick')
    lvl = K.add('SeqEvent_LevelLoaded', X0 + 1900, Y0 + 600, ['MaxTriggerCount=1'])
    K.link(lvl, 'Loaded and Visible', tick, 'Start')
    K.link(tick, 'Finished', tick, 'Start')                       # endless 0.1 s loop
    hud_gate = K.add('SeqAct_Gate', X0 + 2450, Y0 + 600, ['bOpen=False', 'AutoCloseCount=0'], 'open while running')
    K.link(tick, 'Finished', hud_gate, 'In')
    conv = K.add('SeqAct_ConvertToString', X0 + 2700, Y0 + 600, ['bIncludeVarComment=False', 'VarSeparator=""'])
    K.var(conv, 'Inputs', v_time); K.var(conv, 'Output', v_str)
    K.link(hud_gate, 'Out', conv, 'In')
    dt_clear = K.add('SeqAct_DrawText', X0 + 2950, Y0 + 500, [info('', off)], 'removes previous tick text (same offset)')
    dt_show = K.add('SeqAct_DrawText', X0 + 2950, Y0 + 700, [info(hud.get('label', 'TIME  '), off), 'DisplayTimeSeconds=-1.000000'])
    K.var(dt_show, 'String', v_str)
    K.link(conv, 'Out', dt_clear, 'Hide'); K.link(conv, 'Out', dt_show, 'Show')
    # finish text
    v_str_f = K.add('SeqVar_String', X0 + 2700, Y0 + 1000)
    conv_f = K.add('SeqAct_ConvertToString', X0 + 2700, Y0 + 900, ['bIncludeVarComment=False', 'VarSeparator=""'])
    K.var(conv_f, 'Inputs', v_time); K.var(conv_f, 'Output', v_str_f)
    off_f = hud.get('finish_offset', [0, -200])
    dt_fin = K.add('SeqAct_DrawText', X0 + 2950, Y0 + 900,
                   [info(hud.get('finish_label', 'FINISHED  '), off_f), f"DisplayTimeSeconds={hud.get('finish_seconds', 8.0):.6f}"])
    K.var(dt_fin, 'String', v_str_f)
    K.link(timer, 'Out', conv_f, 'In')                            # Timer "Out" fires after Stop
    K.link(conv_f, 'Out', dt_fin, 'Show')

    # --- optional timeout ---
    tmo_s = float(cfg.get('timeout_seconds', 0) or 0)
    tmo = None
    if tmo_s > 0:
        tmo = K.add('SeqAct_Delay', X0 + 900, Y0 - 800, [f'Duration={tmo_s:.6f}', 'bStartWillRestart=True'], 'timeout -> respawn')
        K.link(tmo, 'Finished', *RESPAWN)
        K.link(tmo, 'Finished', tmo, 'Start')                     # keep watching after a respawn

    # --- checkpoints (in order only) ---
    retrig = float(cfg.get('retrigger_delay', 0.5))
    finish_reset = K.add('SeqAct_SetInt', X0 + 1900, Y0 + 200, [], 'finished: allow a new run') if cfg.get('reset_after_finish', True) else None
    if finish_reset:
        K.var(finish_reset, 'Value', const_int(0, X0 + 1900, Y0 + 400)); K.var(finish_reset, 'Target', v_cp)
    for i, c in enumerate(cps):
        y = Y0 + i * 260
        ev = K.add('SeqEvent_Touch', X0, y, [f"Originator=TriggerVolume'{c['trigger']}'", 'MaxTriggerCount=0',
                                            f'ReTriggerDelay={retrig:.6f}'], f"checkpoint {c.get('id', i)}")
        cmp_ = K.add('SeqCond_CompareInt', X0 + 300, y)
        K.var(cmp_, 'A', v_cp); K.var(cmp_, 'B', const_int(i, X0 + 360, y + 120))
        K.link(ev, 'Touched', cmp_, 'In')
        st = K.add('SeqAct_SetInt', X0 + 600, y)
        K.var(st, 'Value', const_int(i + 1, X0 + 660, y + 120)); K.var(st, 'Target', v_cp)
        K.link(cmp_, 'A == B', st, 'In')
        if i == 0:
            K.link(st, 'Out', timer, 'Start'); K.link(st, 'Out', hud_gate, 'Open')
        if i == N - 1:
            K.link(st, 'Out', timer, 'Stop'); K.link(st, 'Out', hud_gate, 'Close'); K.link(st, 'Out', dt_clear, 'Hide')
            if finish_reset:
                K.link(st, 'Out', finish_reset, 'In')
            if tmo:
                K.link(st, 'Out', tmo, 'Stop')
        elif tmo:
            K.link(st, 'Out', tmo, 'Start')

    # --- car (re)spawn -> teleport to start / last checkpoint (the template's spawn points are elsewhere) ---
    if cfg.get('spawn_teleport', True):
        sp_ev = K.add('SeqEvent_CarSpawned_TA', X0, Y0 - 2000, ['MaxTriggerCount=0'], 'car spawned -> respawn point')
        K.link(sp_ev, 'Out', *RESPAWN, delay=0.1)

    # --- fail zones ---
    for j, fz in enumerate(cfg.get('fail_triggers', [])):
        ev = K.add('SeqEvent_Touch', X0 + 900, Y0 - 1200 - j * 200, [f"Originator=TriggerVolume'{fz['trigger']}'", 'MaxTriggerCount=0',
                                                                       f"ReTriggerDelay={fz.get('retrigger_delay', 1.0):.6f}"], 'fail zone')
        K.link(ev, 'Touched', *RESPAWN)

    # --- reset button (poll + release detection) ---
    rb = cfg.get('reset_button')
    if rb:
        action = rb.get('action', 'ChatPreset1'); poll = float(rb.get('poll', 0.05))
        spawn = K.add('SeqEvent_CarSpawned_TA', X0, Y0 - 1600, ['MaxTriggerCount=0'])
        once = K.add('SeqAct_Gate', X0 + 250, Y0 - 1600, ['AutoCloseCount=1'], 'start polling once')
        down = K.add('SeqAct_IsActionPressed_TA', X0 + 500, Y0 - 1600, [f'ActionName="{action}"'], 'reset pressed?')
        up = K.add('SeqAct_IsActionPressed_TA', X0 + 800, Y0 - 1600, [f'ActionName="{action}"'], 'wait for release')
        K.var(down, 'Instigator', v_player); K.var(up, 'Instigator', v_player)
        K.link(spawn, 'Out', once, 'In')
        K.link(once, 'Out', down, 'Check')
        K.link(down, 'False', down, 'Check', delay=poll)
        K.link(down, 'True', *RESPAWN)
        K.link(down, 'True', up, 'Check', delay=poll)
        K.link(up, 'True', up, 'Check', delay=poll)
        K.link(up, 'False', down, 'Check', delay=poll)

    # --- level actors ---
    acts = []
    if cfg.get('map_name'):
        # MAP IMPORTADD renames the level package after the FIRST actor (see UDK_AUTOMATION_GUIDE section 8) -> Note named like the map.
        n = cfg['map_name']
        acts.append('\n'.join([f"      Begin Actor Class=Note Name={n} Archetype=Note'Engine.Default__Note'", '         Location=(X=0,Y=0,Z=300)',
                               f'         Name="{n}"', "         ObjectArchetype=Note'Engine.Default__Note'", '      End Actor']))
    st = cfg['start']
    if 'location' in st:
        acts.append(marker_actor(marker_cls, st['marker'], st['location'], st.get('rotation', (0, 0, 0))))
    for c in cps:
        if 'location' in c:
            acts.append(marker_actor(marker_cls, c['marker'], c['location'], c.get('rotation', (0, 0, 0))))
        if 'volume' in c:
            v = c['volume']; acts.append(trigger_volume(c['trigger'], v['location'], v['extent'], v.get('yaw', 0)))
    for fz in cfg.get('fail_triggers', []):
        if 'volume' in fz:
            v = fz['volume']; acts.append(trigger_volume(fz['trigger'], v['location'], v['extent'], v.get('yaw', 0)))
    level = '\n'.join(['Begin Map', '   Begin Level'] + acts + ['   End Level', 'Begin Surface', 'End Surface', 'End Map', ''])
    return K.text(), level, K


def minimal_example():
    """One TriggerVolume touch -> teleport the player to a target actor (the smallest useful test)."""
    K = Kismet(9000)
    ev = K.add('SeqEvent_Touch', 0, 0, ["Originator=TriggerVolume'SR_TestVolume'", 'MaxTriggerCount=0', 'ReTriggerDelay=0.500000'])
    tp = K.add('SeqAct_Teleport', 300, 0)
    pl = K.add('SeqVar_Player', 280, 150)
    ds = K.add('SeqVar_Object', 360, 150, ["ObjValue=PathNode'SR_TestTarget'"])
    K.link(ev, 'Touched', tp, 'In'); K.var(tp, 'Target', pl); K.var(tp, 'Destination', ds)
    level = '\n'.join(['Begin Map', '   Begin Level',
                       trigger_volume('SR_TestVolume', (0, -6000, 200), (300, 300, 200)),
                       marker_actor('PathNode', 'SR_TestTarget', (0, 0, 200), (0, 16384, 0)),
                       '   End Level', 'Begin Surface', 'End Surface', 'End Map', ''])
    return K.text(), level


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('json', nargs='?', help='course JSON (see example_course.json)')
    ap.add_argument('--out', help='output prefix (default: next to the JSON)')
    ap.add_argument('--minimal', action='store_true', help='write minimal_touch_teleport_{kismet,actors}.t3d')
    a = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    if a.minimal or not a.json:
        kis, level = minimal_example()
        p = os.path.join(here, 'minimal_touch_teleport')
        open(p + '_kismet.t3d', 'w', encoding='latin-1', newline='').write(kis)
        open(p + '_actors.t3d', 'w', encoding='latin-1').write(level)
        print('wrote', p + '_kismet.t3d /', p + '_actors.t3d')
    if a.json:
        cfg = json.load(open(a.json, encoding='utf-8'))
        prefix = a.out or os.path.splitext(os.path.abspath(a.json))[0]
        os.makedirs(os.path.dirname(prefix), exist_ok=True)
        kis, level, K = build(cfg)
        open(prefix + '_kismet.t3d', 'w', encoding='latin-1', newline='').write(kis)
        open(prefix + '_actors.t3d', 'w', encoding='latin-1').write(level)
        print(f'wrote {prefix}_kismet.t3d ({len(K.objs)} sequence objects) and {prefix}_actors.t3d')
