"""Class metadata from compiled UnrealScript packages (UDKGame/Script/*.u) and a typed
tagged-property codec that matches how UDK 2015 (v868) saves objects.

Rules (verified by re-encoding every Seq object of a published community ring map byte-for-byte, see selftest.py):
- Top-level properties are written in PropertyLink order (own class Children chain, then super class),
  only when the value differs from the class default object (CDO). Static arrays per index.
- A top-level non-atomic struct is written as a tagged sub-list of fields that differ from the CDO's value.
- Elements of dynamic arrays of structs are written with ALL non-transient fields (no defaults).
- Transient / deprecated properties are never written.
Values: int, float, bool, str (Str), Name (str subclass NameV), ObjRef or None, dict (struct: {(field, idx): v}),
list (dynamic array), RawV (unknown/opaque bytes).
"""
import os, struct
from upkrw import Package, Reader, Writer, split_name, join_name

CPF_Net = 0x20
CPF_Transient = 0x2000
CPF_Deprecated = 0x20000000
STRUCT_Immutable = 0x20

TAG_TYPE = {'ClassProperty': 'ObjectProperty', 'ComponentProperty': 'ObjectProperty'}   # names written in property tags


def tag_type(p):
    return TAG_TYPE.get(p.typ, p.typ)


def _udk_root():
    """UDK install root: $UDK_ROOT, else the first parent folder of this file that contains UDKGame."""
    if os.environ.get('UDK_ROOT'):
        return os.environ['UDK_ROOT']
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.isdir(os.path.join(d, 'UDKGame')):
            return d
        nd = os.path.dirname(d)
        if nd == d:
            raise SystemExit('Set UDK_ROOT to your UDK 2015 folder (the one that contains UDKGame).')
        d = nd

SCRIPT_DIR = None   # resolved lazily: <UDK_ROOT>/UDKGame/Script


class NameV(str):
    """A Name value (FName); a str so it compares/prints naturally."""
    def __repr__(self):
        return 'Name(%s)' % str.__repr__(self)


class ObjRef:
    """Symbolic object reference. kind 'I' = import path (starts with package), 'E' = export path in the target package."""
    __slots__ = ('kind', 'path', 'cls', 'clspkg', 'idx')

    def __init__(self, kind, path, cls, clspkg, idx=None):
        self.kind, self.path, self.cls, self.clspkg, self.idx = kind, path, cls, clspkg, idx

    def key(self):
        return (self.kind, self.path.lower(), self.cls.lower())

    def __eq__(self, o):
        return isinstance(o, ObjRef) and self.key() == o.key()

    def __hash__(self):
        return hash(self.key())

    def __repr__(self):
        return "%s'%s'%s" % (self.cls, self.path, '' if self.kind == 'I' else '(E)')


class RawV:
    def __init__(self, typ, b, extra=None):
        self.typ, self.b, self.extra = typ, bytes(b), extra

    def __eq__(self, o):
        return isinstance(o, RawV) and (self.typ, self.b, self.extra) == (o.typ, o.b, o.extra)

    def __repr__(self):
        return 'Raw(%s,%s)' % (self.typ, self.b.hex())


class Prop:
    def __init__(self, name, typ, dim, flags):
        self.name, self.typ, self.dim, self.flags = name, typ, dim, flags
        self.struct = None   # StructInfo
        self.inner = None    # Prop
        self.enum = None     # list of names
        self.objclass = None

    @property
    def saved(self):
        return not (self.flags & (CPF_Transient | CPF_Deprecated))

    def __repr__(self):
        return 'Prop(%s %s)' % (self.name, self.typ)


class StructInfo:
    def __init__(self, name, pkg):
        self.name, self.pkg = name, pkg
        self.props = []        # ordered (PropertyLink order)
        self.by_name = {}
        self.flags = 0
        self.super = None
        self.is_class = False
        self.defaults = None   # full values dict for structs; CDO for classes

    def prop(self, name):
        return self.by_name.get(name.lower())

    def __repr__(self):
        return 'Struct(%s)' % self.name


class ScriptPkg:
    def __init__(self, db, name, path):
        self.db, self.name = db, name
        self.P = Package(path)
        self.top = {}
        for i, e in enumerate(self.P.exports, 1):
            self.top.setdefault((self.P.obj_path(i).lower()), i)

    def find(self, path):
        return self.top.get(path.lower(), 0)


class ClassDB:
    def __init__(self, script_dir=None):
        script_dir = script_dir or SCRIPT_DIR or os.path.join(_udk_root(), 'UDKGame', 'Script')
        self.dir = script_dir
        self.pkgs = {}
        self.structs = {}   # (pkgname, export idx) -> StructInfo
        self.files = {f[:-2].lower(): os.path.join(script_dir, f) for f in os.listdir(script_dir) if f.lower().endswith('.u')}

    def pkg(self, name):
        k = name.lower()
        if k not in self.pkgs:
            if k not in self.files:
                raise KeyError('script package %s not found in %s' % (name, self.dir))
            self.pkgs[k] = ScriptPkg(self, name, self.files[k])
        return self.pkgs[k]

    # -- object resolution inside a script package ----------------------------
    def resolve(self, sp, idx):
        """(ScriptPkg, export idx) for a ref in sp (follows imports)."""
        if idx > 0:
            return sp, idx
        if idx == 0:
            return None, 0
        path = sp.P.obj_path(idx)
        root = path.split('.')[0]
        other = self.pkg(root)
        j = other.find('.'.join(path.split('.')[1:]))
        if not j:
            raise KeyError('cannot resolve %s' % path)
        return other, j

    def find_class(self, name, package=None):
        cands = [package] if package else ['Engine', 'TAGame', 'GameFramework', 'ProjectX', 'UDKBase', 'Core', 'GFxUI']
        for pk in cands:
            try:
                sp = self.pkg(pk)
            except KeyError:
                continue
            i = sp.find(name)
            if i and sp.P.exports[i - 1]['cls'] == 0:
                return self.struct(sp, i)
        for pk in sorted(self.files):
            sp = self.pkg(pk)
            i = sp.find(name)
            if i and sp.P.exports[i - 1]['cls'] == 0:
                return self.struct(sp, i)
        raise KeyError('class %s not found' % name)

    # -- metadata --------------------------------------------------------------
    def struct(self, sp, idx):
        key = (sp.name.lower(), idx)
        if key in self.structs:
            return self.structs[key]
        P = sp.P
        e = P.exports[idx - 1]
        cls = P.obj_class(idx)
        si = StructInfo(P.name_str(e['name']), sp.name)
        si.is_class = cls == 'Class'
        si._sp, si._idx = sp, idx
        self.structs[key] = si
        r = Reader(P.data[idx - 1], 0)
        r.i32()                    # NetIndex
        if not si.is_class:
            r.p += 8               # 'None' (script properties; UClass objects have none)
        r.i32()                    # Next
        sup = r.i32(); r.i32()     # SuperStruct, ScriptText
        child = r.i32()
        r.i32(); r.i32(); r.i32()  # CppText, Line, TextPos
        r.i32(); ssz = r.i32(); r.p += ssz
        own = []
        while child:
            ce = P.exports[child - 1]
            ccls = P.obj_class(child)
            if ccls.endswith('Property'):
                own.append(self.prop(sp, child))
            child = struct.unpack_from('<i', P.data[child - 1], 12)[0]
        if sup:
            ssp, sidx = self.resolve(sp, sup)
            si.super = self.struct(ssp, sidx)
        si.props = own + (si.super.props if si.super else [])
        for p in reversed(si.props):
            si.by_name[p.name.lower()] = p
        if cls == 'ScriptStruct':
            si.flags = r.u32()
            base = dict(si.super.defaults) if si.super else {}
            vals = self.zero_struct(si, base)
            self.read_tags(Codec(sp.P, sp.name), r, len(P.data[idx - 1]), si, vals, full_elem=False)
            si.defaults = vals
        elif si.is_class:
            si.defaults = None  # lazy (cdo)
            si._sp, si._idx = sp, idx
        return si

    def prop(self, sp, idx):
        P = sp.P
        r = Reader(P.data[idx - 1], 0)
        r.i32(); r.p += 8; r.i32()
        dim = r.i32(); flags = r.u64(); r.p += 8; r.i32()
        if flags & CPF_Net:
            r.u16()
        typ = P.obj_class(idx)
        p = Prop(P.name_str(P.exports[idx - 1]['name']), typ, dim, flags)
        if typ == 'StructProperty':
            ssp, si = self.resolve(sp, r.i32())
            p.struct = self.struct(ssp, si)
        elif typ == 'ArrayProperty':
            isp, ii = self.resolve(sp, r.i32())
            p.inner = self.prop(isp, ii)
        elif typ == 'ByteProperty':
            en = r.i32()
            if en:
                esp, ei = self.resolve(sp, en)
                er = Reader(esp.P.data[ei - 1], 0)
                er.i32(); er.p += 8; er.i32()
                n = er.i32()
                p.enum = [esp.P.name_str((er.i32(), er.i32())) for _ in range(n)]
                p.enum_name = esp.P.obj_name(ei)
        elif typ in ('ObjectProperty', 'ComponentProperty', 'ClassProperty', 'InterfaceProperty'):
            p.objclass = r.i32()
        return p

    def cdo(self, si):
        """Full default values of a class (CDO chain merged)."""
        if si.defaults is None:
            vals = dict(self.cdo(si.super)) if si.super else {}
            sp = si._sp
            i = sp.find('Default__' + si.name)
            if i:
                b = sp.P.data[i - 1]
                r = Reader(b, 4)
                self.read_tags(Codec(sp.P, sp.name), r, len(b), si, vals, full_elem=False)
            si.defaults = vals
        return si.defaults

    # -- zero values -------------------------------------------------------------
    def zero(self, p):
        t = p.typ
        if t == 'IntProperty': return 0
        if t == 'FloatProperty': return 0.0
        if t == 'BoolProperty': return False
        if t == 'ByteProperty': return NameV(p.enum[0]) if p.enum else 0
        if t == 'NameProperty': return NameV('None')
        if t == 'StrProperty': return ''
        if t == 'QWordProperty': return 0
        if t in ('ObjectProperty', 'ComponentProperty', 'ClassProperty', 'InterfaceProperty'): return None
        if t == 'ArrayProperty': return []
        if t == 'StructProperty':
            return dict(p.struct.defaults) if p.struct.defaults is not None else self.zero_struct(p.struct, {})
        return None

    def zero_struct(self, si, base):
        vals = {}
        for p in si.props:
            for k in range(p.dim):
                vals[(p.name, k)] = base.get((p.name, k), None) if (p.name, k) in base else self.zero(p)
        return vals

    # -- tagged reading ------------------------------------------------------------
    def read_tags(self, C, r, end, si, vals, full_elem):
        """Read a tagged property list into vals (dict, overlaid)."""
        P = C.P
        while r.p < end:
            name = P.name_str((r.i32(), r.i32()))
            if name == 'None':
                return
            typ = P.name_str((r.i32(), r.i32()))
            size = r.i32(); aidx = r.i32()
            extra = None
            if typ == 'StructProperty' or typ == 'ByteProperty':
                extra = P.name_str((r.i32(), r.i32()))
            elif typ == 'BoolProperty':
                extra = r.u8()
            start = r.p
            p = si.prop(name)
            if p is None or tag_type(p) != typ:
                vals[(name, aidx)] = RawV(typ, r.raw(size), extra)
            else:
                key = (p.name, aidx)
                vals[key] = self.read_value(C, r, p, size, extra, vals.get(key), top=True)
            r.p = start + size
        raise ValueError('property list ran past end')

    def read_value(self, C, r, p, size, extra, default, top=False):
        t = p.typ
        if t == 'BoolProperty':
            return bool(extra) if top else bool(r.u8())
        if t == 'ByteProperty':
            if top and extra and extra != 'None':
                return NameV(C.P.name_str((r.i32(), r.i32())))
            return r.u8()
        if t == 'IntProperty': return r.i32()
        if t == 'FloatProperty': return r.f32()
        if t == 'QWordProperty': return r.u64()
        if t == 'NameProperty': return NameV(C.P.name_str((r.i32(), r.i32())))
        if t == 'StrProperty': return r.fstr()
        if t in ('ObjectProperty', 'ComponentProperty', 'ClassProperty', 'InterfaceProperty'):
            return C.ref(r.i32())
        if t == 'StructProperty':
            si = p.struct
            if si.flags & STRUCT_Immutable:
                return self.read_bin_struct(C, r, si)
            vals = dict(default) if isinstance(default, dict) else self.zero(p)
            self.read_tags(C, r, r.p + size if size is not None else len(r.d), si, vals, False)
            return vals
        if t == 'ArrayProperty':
            n = r.i32()
            out = []
            ip = p.inner
            for _ in range(n):
                if ip.typ == 'StructProperty' and not (ip.struct.flags & STRUCT_Immutable):
                    vals = self.zero(ip)
                    self.read_tags(C, r, len(r.d), ip.struct, vals, True)
                    out.append(vals)
                else:
                    out.append(self.read_value(C, r, ip, None, None, None))
            return out
        if t == 'DelegateProperty':
            return RawV(t, r.raw(12))
        raise ValueError('cannot read %s' % t)

    def read_bin_struct(self, C, r, si):
        vals = {}
        for p in si.props:
            for k in range(p.dim):
                if p.typ == 'BoolProperty':
                    vals[(p.name, k)] = bool(r.u32())
                elif p.typ == 'StructProperty':
                    vals[(p.name, k)] = self.read_bin_struct(C, r, p.struct)
                else:
                    vals[(p.name, k)] = self.read_value(C, r, p, None, None, None)
        return vals

    # -- tagged writing ----------------------------------------------------------------
    def write_tags(self, C, w, si, vals, defaults):
        """defaults None => write every saved property (array element mode)."""
        for p in si.props:
            if not p.saved:
                continue
            for k in range(p.dim):
                key = (p.name, k)
                v = vals.get(key) if key in vals else self.zero(p)
                if defaults is not None:
                    d = defaults.get(key) if key in defaults else self.zero(p)
                    if v == d:
                        continue
                    sub_def = d
                else:
                    sub_def = None
                self.write_tag(C, w, p, k, v, sub_def)
        for key, v in vals.items():   # unknown properties kept raw
            if isinstance(v, RawV) and si.prop(key[0]) is None:
                w.raw(C.fname(key[0])); w.raw(C.fname(v.typ)); w.i32(len(v.b)); w.i32(key[1])
                if v.typ in ('StructProperty', 'ByteProperty'):
                    w.raw(C.fname(v.extra))
                elif v.typ == 'BoolProperty':
                    w.u8(v.extra)
                w.raw(v.b)
        w.raw(C.fname('None'))

    def write_tag(self, C, w, p, k, v, default):
        if isinstance(v, RawV):
            w.raw(C.fname(p.name)); w.raw(C.fname(v.typ)); w.i32(len(v.b)); w.i32(k)
            if v.typ in ('StructProperty', 'ByteProperty'):
                w.raw(C.fname(v.extra))
            elif v.typ == 'BoolProperty':
                w.u8(v.extra)
            w.raw(v.b); return
        w.raw(C.fname(p.name)); w.raw(C.fname(tag_type(p)))
        t = p.typ
        if t == 'BoolProperty':
            w.i32(0); w.i32(k); w.u8(1 if v else 0); return
        body = Writer()
        extra = None
        if t == 'StructProperty':
            extra = C.fname(p.struct.name)
        elif t == 'ByteProperty':
            extra = C.fname(p.enum_name if p.enum else 'None')
        if t == 'StructProperty' and not (p.struct.flags & STRUCT_Immutable):
            self.write_tags(C, body, p.struct, v, default)
        elif t == 'ByteProperty' and p.enum:
            body.raw(C.fname(v if isinstance(v, str) else p.enum[v]))
        else:
            self.write_value(C, body, p, v)
        w.i32(len(body.b)); w.i32(k)
        if extra is not None:
            w.raw(extra)
        w.raw(body.b)

    def write_value(self, C, w, p, v):
        t = p.typ
        if t == 'BoolProperty': w.u8(1 if v else 0)
        elif t == 'ByteProperty': w.u8(v if isinstance(v, int) else p.enum.index(v))
        elif t == 'IntProperty': w.i32(v)
        elif t == 'FloatProperty': w.f32(v)
        elif t == 'QWordProperty': w.u64(v)
        elif t == 'NameProperty': w.raw(C.fname(v))
        elif t == 'StrProperty': w.fstr(v)
        elif t in ('ObjectProperty', 'ComponentProperty', 'ClassProperty', 'InterfaceProperty'): w.i32(C.idx(v))
        elif t == 'DelegateProperty': w.raw(v.b)
        elif t == 'StructProperty':
            if p.struct.flags & STRUCT_Immutable:
                self.write_bin_struct(C, w, p.struct, v)
            else:
                self.write_tags(C, w, p.struct, v, None)
        elif t == 'ArrayProperty':
            w.i32(len(v))
            for x in v:
                self.write_value(C, w, p.inner, x)
        else:
            raise ValueError('cannot write %s' % t)

    def write_bin_struct(self, C, w, si, v):
        for p in si.props:
            for k in range(p.dim):
                x = v[(p.name, k)]
                if p.typ == 'BoolProperty':
                    w.u32(1 if x else 0)
                elif p.typ == 'StructProperty':
                    self.write_bin_struct(C, w, p.struct, x)
                else:
                    self.write_value(C, w, p, x)


class Codec:
    """Maps package-local indices <-> symbolic refs/names for one package."""

    def __init__(self, P, script_name=None, create=False):
        self.P, self.script, self.create = P, script_name, create
        self.export_override = {}   # export path(lower) -> idx for new exports

    def ref(self, i):
        if i == 0:
            return None
        P = self.P
        path = P.obj_path(i)
        cls = P.obj_class(i)
        if i < 0:
            clspkg = P.name_str(P.imports[-i - 1]['cpkg'])
            return ObjRef('I', path, cls, clspkg, i)
        c = P.exports[i - 1]['cls']
        clspkg = (self.script or '?') if c > 0 else ('Core' if c == 0 else P.obj_path(c).split('.')[0])
        if self.script:
            return ObjRef('I', self.script + '.' + path, cls, clspkg)
        return ObjRef('E', path, cls, clspkg, i)

    def idx(self, ref):
        if ref is None:
            return 0
        P = self.P
        if ref.kind == 'E':
            if ref.idx is not None and ref.idx > 0:
                return ref.idx
            k = ref.path.lower()
            if k in self.export_override:
                return self.export_override[k]
            for i in range(1, len(P.exports) + 1):
                if P.obj_path(i).lower() == k:
                    return i
            raise KeyError('export %s not found' % ref.path)
        i = P.find_import(ref.path, ref.cls)
        if i:
            return i
        if not self.create:
            raise KeyError('import %s not found' % ref.path)
        return P.ensure_import(ref.path, ref.cls, ref.clspkg)

    def fname(self, s):
        i, n = self.P.fname(s, add=self.create)
        return struct.pack('<ii', i, n)

