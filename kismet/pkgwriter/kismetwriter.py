"""Add Kismet objects from clipboard-format text to a saved UDK map package.

Usage: python -I kismetwriter.py <base.udk> <kismet.t3d> <out.udk> [--ref-map <any_map_with_kismet.udk>]

Each Begin Object block becomes a new export (Outer = the ParentSequence, default Main_Sequence;
ObjectArchetype = class default, written as 0 like UDK). Properties are merged onto the class
default object (read from UDKGame/Script/*.u) and saved as UDK saves them (delta vs CDO, array
struct elements with all fields). The new objects are appended to the sequence's SequenceObjects.
"""
import sys, os, copy, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from upkrw import Package, Writer, Reader
from classdb import ClassDB, Codec, ObjRef, NameV, STRUCT_Immutable
import t3d

HERE = os.path.dirname(os.path.abspath(__file__))
# Optional: a saved map that already uses the Kismet classes you write; export flags are copied from it
# when the base map has no object of that class yet. Set RLUDK_REF_MAP or pass --ref-map.
REF_MAP = os.environ.get('RLUDK_REF_MAP')
DEFAULT_SEQ_FLAGS = 0x0007000100000000   # RF_Transactional|LoadForClient|LoadForServer|LoadForEdit, as on every Seq export in base/reference map
RF_Native = 0x04000000 << 32
SKIP_KEYS = {'name', 'objectarchetype', 'class'}


class RecordingCodec(Codec):
    def idx(self, ref):
        i = Codec.idx(self, ref)
        if i and hasattr(self, 'seen'):
            self.seen.append(i)
        return i


def encode_object(db, C, si, vals, cdo, net_index=-1):
    w = Writer(); w.i32(net_index)
    C.seen = []
    db.write_tags(C, w, si, vals, cdo)
    deps = []
    for x in C.seen:
        if x > 0 and x not in deps:
            deps.append(x)
    del C.seen
    return bytes(w.b), deps


class KismetWriter:
    def __init__(self, base_path, ref_path=REF_MAP, log=print):
        self.P = Package(base_path)
        self.db = ClassDB()
        self.C = RecordingCodec(self.P, create=True)
        self.ref_path = ref_path
        self._ref = None
        self.log = log

    # ---------------------------------------------------------------- helpers
    def class_flags(self, cname):
        P = self.P
        for i in range(1, len(P.exports) + 1):
            if P.obj_class(i) == cname:
                return P.exports[i - 1]['flags'], 'base'
        if self.ref_path and os.path.exists(self.ref_path):
            if self._ref is None:
                self._ref = Package(self.ref_path)
            F = self._ref
            for i in range(1, len(F.exports) + 1):
                if F.obj_class(i) == cname:
                    return F.exports[i - 1]['flags'], 'ref'
        return DEFAULT_SEQ_FLAGS, 'default'

    def find_sequence(self, name):
        P = self.P
        hits = [i for i in P.find_export(name) if P.obj_class(i) in ('Sequence',)]
        if len(hits) != 1:
            raise SystemExit('sequence %s: %d matches in base map' % (name, len(hits)))
        return hits[0]

    def resolve_ref(self, cls, path, new):
        P = self.P
        last = path.split('.')[-1]
        if last.lower() in new:
            return new[last.lower()]
        hits = []
        for i in range(1, len(P.exports) + 1):
            if P.name_str(P.exports[i - 1]['name']).lower() != last.lower():
                continue
            if '.' in path and not P.obj_path(i).lower().endswith(path.lower()):
                continue
            if cls and cls.lower() not in ('class', 'object') and P.obj_class(i).lower() != cls.lower():
                continue
            hits.append(i)
        if len(hits) > 1:
            lvl = [i for i in hits if P.obj_name(P.exports[i - 1]['outer']) == 'PersistentLevel']
            hits = lvl if len(lvl) == 1 else hits
        if len(hits) == 1:
            return self.C.ref(hits[0])
        if len(hits) > 1:
            raise SystemExit("ambiguous reference %s'%s' (%d exports)" % (cls, path, len(hits)))
        if '.' in path:
            root = path.split('.')[0]
            if cls.lower() == 'class':
                return ObjRef('I', path, 'Class', 'Core')
            csi = self.db.find_class(cls)
            self.db.pkg(root)  # must be a script package we know
            return ObjRef('I', path, cls, csi._sp.name)
        raise SystemExit("unresolved reference %s'%s' (no such export in base map, not a new object)" % (cls, path))

    def convert(self, node, p, base, new):
        db = self.db
        t = p.typ
        kind = node[0]
        if t == 'StructProperty':
            if kind != 'list':
                raise ValueError('%s: struct value expected' % p.name)
            v = copy.deepcopy(base) if isinstance(base, dict) else db.zero(p)
            for it in node[1]:
                if it[0] != 'kv':
                    raise ValueError('%s: struct field expected, got %r' % (p.name, it))
                _, key, idx, val = it
                fp = p.struct.prop(key)
                if fp is None:
                    raise ValueError('struct %s has no field %s' % (p.struct.name, key))
                k = (fp.name, idx or 0)
                v[k] = self.convert(val, fp, v.get(k), new)
            return v
        if t == 'ArrayProperty':
            if kind != 'list':
                node = ('list', [node])
            return [self.convert(it, p.inner, db.zero(p.inner), new) for it in node[1]]
        if t in ('ObjectProperty', 'ComponentProperty', 'ClassProperty', 'InterfaceProperty'):
            if kind == 'ref':
                return self.resolve_ref(node[1], node[2], new)
            if kind == 'atom' and node[1].lower() == 'none':
                return None
            raise ValueError('%s: object reference expected, got %r' % (p.name, node))
        text = node[1] if kind in ('atom', 'str') else None
        if text is None:
            raise ValueError('%s: scalar expected, got %r' % (p.name, node))
        if t == 'IntProperty':
            return int(text)
        if t == 'FloatProperty':
            return float(text.rstrip('fF'))
        if t == 'BoolProperty':
            return text.lower() in ('true', '1', 'yes')
        if t == 'NameProperty':
            return NameV(text if text else 'None')
        if t == 'StrProperty':
            return text
        if t == 'ByteProperty':
            if p.enum:
                if text.lstrip('-').isdigit():
                    return NameV(p.enum[int(text)])
                hit = [e for e in p.enum if e.lower() == text.lower()]
                if not hit:
                    raise ValueError('%s: %s not in enum %s' % (p.name, text, p.enum_name))
                return NameV(hit[0])
            return int(text)
        raise ValueError('%s: unsupported property type %s' % (p.name, t))

    # ---------------------------------------------------------------- main
    def add_kismet(self, t3d_path):
        P, db, C = self.P, self.db, self.C
        objs = t3d.parse_file(t3d_path)
        if not objs:
            raise SystemExit('no objects in %s' % t3d_path)
        # target sequence
        seq_names = set()
        for o in objs:
            for key, idx, node, ln in o.props:
                if key.lower() == 'parentsequence' and node[0] == 'ref':
                    seq_names.add(node[2].split('.')[-1])
        if len(seq_names) > 1:
            raise SystemExit('objects target several sequences: %s' % seq_names)
        seq = self.find_sequence(seq_names.pop() if seq_names else 'Main_Sequence')
        seq_path = P.obj_path(seq)
        self.log('target sequence: %s (export %d)' % (seq_path, seq))
        taken = {P.name_str(e['name']).lower() for e in P.exports if e['outer'] == seq}
        # phase 1: create exports
        new = {}
        plan = []
        for o in objs:
            si = self.db.find_class(o.cls)
            for key, idx, node, ln in o.props:
                if key.lower() == 'objectarchetype' and node[0] == 'ref':
                    if node[2].split('.')[-1].lower() != ('default__' + si.name).lower():
                        raise SystemExit('%s: custom ObjectArchetype %s not supported' % (o.name, node[2]))
            name = o.name
            if name.lower() in taken or name.lower() in new:
                raise SystemExit('object name %s already exists in %s; rename it in the text' % (name, seq_path))
            cls_imp = P.ensure_import('%s.%s' % (si._sp.name, si.name), 'Class', 'Core')
            flags, src = self.class_flags(si.name)
            idx = P.add_export(cls_imp, seq, name, flags, b'')
            ref = ObjRef('E', P.obj_path(idx), si.name, si._sp.name, idx)
            new[name.lower()] = ref
            plan.append((o, si, idx))
            self.log('  + export %d %s (%s.%s, flags %x from %s)' % (idx, name, si._sp.name, si.name, flags, src))
        # phase 2: values + encode
        seq_ref = C.ref(seq)
        for o, si, idx in plan:
            cdo = db.cdo(si)
            vals = copy.deepcopy(cdo)
            for key, aidx, node, ln in o.props:
                if key.lower() in SKIP_KEYS:
                    continue
                p = si.prop(key)
                if p is None:
                    raise SystemExit('line %d: class %s has no property %s' % (ln, si.name, key))
                try:
                    if aidx is not None and p.typ == 'ArrayProperty':
                        k = (p.name, 0)
                        lst = list(vals.get(k) or [])
                        while len(lst) <= aidx:
                            lst.append(db.zero(p.inner))
                        lst[aidx] = self.convert(node, p.inner, lst[aidx], new)
                        vals[k] = lst
                    else:
                        if aidx is not None and aidx >= p.dim:
                            raise ValueError('index %d out of range for %s[%d]' % (aidx, p.name, p.dim))
                        k = (p.name, aidx or 0)
                        vals[k] = self.convert(node, p, vals.get(k), new)
                except (ValueError, KeyError) as ex:
                    raise SystemExit('line %d (%s.%s): %s' % (ln, o.name, key, ex))
            pk = ('ParentSequence', 0)
            if vals.get(pk) != seq_ref:
                vals[pk] = seq_ref
            data, deps = encode_object(db, C, si, vals, cdo)
            if not (si._sp.P.exports[si._idx - 1]['flags'] & RF_Native):
                deps.append(P.exports[idx - 1]['cls'])
            P.data[idx - 1] = data
            P.exports[idx - 1]['size'] = len(data)
            P.depends[idx - 1] = deps
        # phase 3: sequence SequenceObjects
        ssi = db.find_class(P.obj_class(seq))
        scdo = db.cdo(ssi)
        b = P.data[seq - 1]
        svals = copy.deepcopy(scdo)
        r = Reader(b, 4)
        db.read_tags(C, r, len(b), ssi, svals, False)
        tail = b[r.p:]
        net = struct.unpack_from('<i', b, 0)[0]
        chk, chk_deps = encode_object(db, C, ssi, svals, scdo, net)
        if chk + tail != b:
            raise SystemExit('sanity check failed: cannot re-encode %s byte-identically' % seq_path)
        so = list(svals.get(('SequenceObjects', 0)) or [])
        so += [new[o.name.lower()] for o, si, idx in plan]
        svals[('SequenceObjects', 0)] = so
        data, deps = encode_object(db, C, ssi, svals, scdo, net)
        P.data[seq - 1] = data + tail
        if chk_deps == P.depends[seq - 1]:
            P.depends[seq - 1] = deps
        else:
            P.depends[seq - 1] = P.depends[seq - 1] + [idx for o, si, idx in plan]
        self.log('%s.SequenceObjects: %d -> %d entries' % (seq_path, len(so) - len(plan), len(so)))
        return [idx for o, si, idx in plan]

    def save(self, path):
        return self.P.save(path)


def main(argv):
    args = [a for a in argv if not a.startswith('--')]
    fr = REF_MAP
    if '--ref-map' in argv:
        fr = argv[argv.index('--ref-map') + 1]
        args.remove(fr)
    if len(args) != 3:
        print(__doc__); return 2
    base, kis, out = args
    if os.path.abspath(out).lower() == os.path.abspath(base).lower():
        raise SystemExit('refusing to overwrite the base map')
    kw = KismetWriter(base, fr)
    kw.add_kismet(kis)
    data = kw.save(out)
    print('wrote %s (%d bytes, %d exports, %d imports, %d names)' % (out, len(data), len(kw.P.exports), len(kw.P.imports), len(kw.P.names)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
