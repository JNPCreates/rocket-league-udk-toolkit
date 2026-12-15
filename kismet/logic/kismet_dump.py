"""Read back the Kismet of a saved map (.udk) and print it as a link graph (read-only).
Used to verify a paste (save the map first) and to study reference maps.
Usage: python -I kismet_dump.py <map.udk> [--json out.json]
"""
import sys, json, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from upk import Package, Reader  # noqa: E402

SKIP = {'ObjPosX', 'ObjPosY', 'DrawWidth', 'DrawHeight', 'ObjInstanceVersion', 'ParentSequence', 'MaxWidth', 'OutputLinks', 'InputLinks',
        'VariableLinks', 'EventLinks', 'bDrawLast', 'bDrawFirst', 'ObjColor', 'ObjName'}


def load(path):
    P = Package(path)

    def parse_arr(raw):  # arrays of structs come back raw from upk.py: parse tagged struct elements
        _, n, data = raw
        r = Reader(data, 0); out = []
        try:
            for _ in range(n):
                out.append(P.read_props(r, len(data), True))
            if r.p == len(data):
                return out
        except Exception:
            pass
        return None

    def fix(v):
        if isinstance(v, tuple) and v and v[0] == 'rawarray':
            a = parse_arr(v)
            return fix(a) if a is not None else '<raw array %d>' % v[1]
        if isinstance(v, tuple) and v and v[0] == 'obj':
            return '@' + (P.obj_name(v[1]) or 'None')
        if isinstance(v, list):
            return [fix(x) for x in v]
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        return v

    D = {}
    for i, e in enumerate(P.exports, 1):
        c = P.class_name(i)
        if c.startswith(('Seq', 'Sequence')):
            try:
                pr = fix(P.props(i))
            except Exception as ex:
                pr = {'ERR': str(ex)}
            D[e['name']] = dict(cls=c, outer=P.obj_name(e['outer']), props=pr)
    return D


def show(D):
    def vdesc(n):
        o = D.get(n)
        if not o:
            return n
        p = o['props']; s = '%s:%s' % (o['cls'].replace('SeqVar_', ''), n)
        if 'VarName' in p: s += '[%s]' % p['VarName']
        if 'FindVarName' in p: s += '->%s' % p['FindVarName']
        for k in ('IntValue', 'ObjValue', 'StrValue', 'FloatValue', 'bValue', 'ObjList'):
            if k in p: s += '=%s' % (p[k],)
        return s
    for n, o in D.items():
        c, p = o['cls'], o['props']
        if c.startswith('SeqVar') or c.startswith('SequenceFrame'):
            continue
        extra = {k: v for k, v in p.items() if k not in SKIP}
        print('\n## %s (%s) in %s  %s' % (n, c, o['outer'], json.dumps(extra, default=str)[:300]))
        for i, ol in enumerate(p.get('OutputLinks', []) if isinstance(p.get('OutputLinks'), list) else []):
            links = ol.get('Links') or []
            if links:
                d = ol.get('ActivateDelay') or 0
                print('   out[%d] %s -> %s%s' % (i, ol.get('LinkDesc', ''), ', '.join('%s#%s' % (l.get('LinkedOp'), l.get('InputLinkIdx', 0)) for l in links),
                                             ' (delay %.2f)' % d if d else ''))
        for v in p.get('VariableLinks', []) if isinstance(p.get('VariableLinks'), list) else []:
            lv = v.get('LinkedVariables') or []
            if lv:
                print('   var %s: %s' % (v.get('LinkDesc', ''), ', '.join(vdesc(x.lstrip('@')) for x in lv if isinstance(x, str))))


if __name__ == '__main__':
    D = load(sys.argv[1])
    if '--json' in sys.argv:
        json.dump(D, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1, default=str)
    from collections import Counter
    print(Counter(o['cls'] for o in D.values()))
    show(D)
