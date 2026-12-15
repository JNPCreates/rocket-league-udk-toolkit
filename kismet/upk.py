"""Minimal UE3 package reader (names/imports/exports + property tags). Read-only."""
import struct, zlib


KNOWN = {'IntProperty', 'FloatProperty', 'BoolProperty', 'ObjectProperty', 'InterfaceProperty', 'NameProperty',
         'StrProperty', 'ByteProperty', 'ArrayProperty', 'StructProperty', 'ClassProperty', 'DelegateProperty',
         'MapProperty', 'ComponentProperty', 'QWordProperty'}


ATOMIC = {'Guid', 'Box', 'IntPoint', 'Vector4', 'BoxSphereBounds', 'TwoVectors', 'Cylinder', 'Sphere'}


class Reader:
    def __init__(self, data, pos=0):
        self.d = data
        self.p = pos

    def i32(self):
        v = struct.unpack_from('<i', self.d, self.p)[0]; self.p += 4; return v

    def u32(self):
        v = struct.unpack_from('<I', self.d, self.p)[0]; self.p += 4; return v

    def u16(self):
        v = struct.unpack_from('<H', self.d, self.p)[0]; self.p += 2; return v

    def u64(self):
        v = struct.unpack_from('<Q', self.d, self.p)[0]; self.p += 8; return v

    def f32(self):
        v = struct.unpack_from('<f', self.d, self.p)[0]; self.p += 4; return v

    def u8(self):
        v = self.d[self.p]; self.p += 1; return v

    def fstr(self):
        n = self.i32()
        if n == 0:
            return ''
        if n > 0:
            s = self.d[self.p:self.p + n - 1].decode('latin-1'); self.p += n
        else:
            n = -n
            s = self.d[self.p:self.p + 2 * (n - 1)].decode('utf-16-le'); self.p += 2 * n
        return s


def _decompress_chunks(raw, chunks):
    """Build a virtual uncompressed buffer from UE3 compressed chunks (zlib only)."""
    size = max(c[0] + c[1] for c in chunks)
    out = bytearray(size)
    # header part (uncompressed, before first chunk) is copied as is
    first_comp = min(c[2] for c in chunks)
    out[0:min(first_comp, size)] = raw[0:min(first_comp, size)]
    for uo, us, co, cs in chunks:
        r = Reader(raw, co)
        tag = r.u32(); block = r.u32(); csz = r.u32(); usz = r.u32()
        if tag != 0x9E2A83C1:
            raise ValueError('bad compressed chunk tag %x' % tag)
        blocks = []
        tot = 0
        while tot < usz:
            c, u = r.u32(), r.u32(); blocks.append((c, u)); tot += u
        pos = uo
        for c, u in blocks:
            blk = raw[r.p:r.p + c]; r.p += c
            try:
                dec = zlib.decompress(blk)
            except zlib.error:
                raise ValueError('chunk is not zlib (LZO?) - unsupported')
            out[pos:pos + len(dec)] = dec; pos += len(dec)
    return bytes(out)


class Package:
    def __init__(self, path):
        with open(path, 'rb') as f:
            raw = f.read()
        self.path = path
        r = Reader(raw)
        if r.u32() != 0x9E2A83C1:
            raise ValueError('not a UE3 package (maybe still encrypted)')
        self.version = r.u16(); self.licensee = r.u16()
        r.u32()  # header size
        r.fstr()  # folder
        self.flags = r.u32()
        nc, no = r.i32(), r.i32()
        ec, eo = r.i32(), r.i32()
        ic, io_ = r.i32(), r.i32()
        r.i32()  # depends
        r.i32(); r.i32(); r.i32(); r.i32()  # guids offset/counts, thumbnails
        r.p += 16
        gc = r.i32(); r.p += 12 * gc
        r.u32(); r.u32()  # engine, cooker
        comp = r.u32()
        cc = r.i32()
        chunks = [(r.i32(), r.i32(), r.i32(), r.i32()) for _ in range(cc)]
        if comp and chunks:
            raw = _decompress_chunks(raw, chunks)
        self.d = raw
        r = Reader(raw, no)
        self.names = []
        for _ in range(nc):
            self.names.append(r.fstr()); r.u64()
        r = Reader(raw, io_)
        self.imports = []
        for _ in range(ic):
            pk = self.nm(r); cl = self.nm(r); outer = r.i32(); name = self.nm(r)
            self.imports.append(dict(package=pk, cls=cl, outer=outer, name=name))
        r = Reader(raw, eo)
        self.exports = []
        for _ in range(ec):
            e = {}
            e['cls'] = r.i32(); e['super'] = r.i32(); e['outer'] = r.i32()
            e['name'] = self.nm(r); e['arch'] = r.i32()
            e['flags'] = r.u64(); e['size'] = r.i32(); e['offset'] = r.i32()
            if self.licensee == 34:
                r.u32()  # RL: extra dword before ExportFlags
            r.u32()
            n = r.i32(); r.p += 4 * n
            r.p += 16
            r.u32()
            self.exports.append(e)
        self.pkgname = None

    def nm(self, r):
        i = r.i32(); n = r.i32()
        if not 0 <= i < len(self.names):
            raise ValueError('bad name index %d' % i)
        s = self.names[i]
        return s if n == 0 else '%s_%d' % (s, n - 1)

    def obj_name(self, idx):
        if idx == 0:
            return None
        if idx > 0:
            return self.exports[idx - 1]['name']
        return self.imports[-idx - 1]['name']

    def class_name(self, idx):
        """Class name of export idx(1-based)."""
        c = self.exports[idx - 1]['cls']
        return self.obj_name(c) if c else 'Class'

    def path(self, idx, root=None):
        parts = []
        while idx != 0:
            if idx > 0:
                e = self.exports[idx - 1]; parts.append(e['name']); idx = e['outer']
            else:
                e = self.imports[-idx - 1]; parts.append(e['name']); idx = e['outer']
                if idx == 0:
                    # top-level import: its name is the package
                    pass
        if root and not (idx == 0 and False):
            pass
        return '.'.join(reversed(parts))

    def full_path(self, idx, pkgname):
        """Dotted path; exports with no outer chain root get the file's package name prefixed."""
        parts = []
        i = idx
        rooted_import = False
        while i != 0:
            if i > 0:
                e = self.exports[i - 1]; parts.append(e['name']); i = e['outer']
            else:
                e = self.imports[-i - 1]; parts.append(e['name']); i = e['outer']
                if i == 0:
                    rooted_import = True
        if not rooted_import:
            parts.append(pkgname)
        return '.'.join(reversed(parts))

    def class_of_ref(self, idx):
        if idx > 0:
            return self.class_name(idx)
        if idx < 0:
            return self.imports[-idx - 1]['cls']
        return None

    # ---- properties -------------------------------------------------
    def props(self, ex_idx):
        e = self.exports[ex_idx - 1]
        r = Reader(self.d, e['offset'])
        end = e['offset'] + e['size']
        if (e['flags'] >> 32) & 0x02000000:  # RF_HasStack: FStateFrame precedes data
            node = r.i32(); r.i32(); r.u64(); r.u16()
            if node:
                r.i32()
        r.i32()  # net index
        base = r.p
        last = None
        for extra in (0, 4, 12):  # UComponent: TemplateOwnerClass (+TemplateName)
            r.p = base + extra
            try:
                return self.read_props(r, end, strict=True)
            except Exception as ex:
                last = ex
        raise ValueError('cannot parse props of export %d: %s' % (ex_idx, last))

    def read_props(self, r, end, strict=False):
        out = {}
        while r.p < end:
            name = self.nm(r)
            if name == 'None':
                break
            typ = self.nm(r)
            if strict and typ not in KNOWN:
                raise ValueError('bad type %s' % typ)
            size = r.i32(); aidx = r.i32()
            sname = None; boolv = None; ename = None
            if typ == 'StructProperty':
                sname = self.nm(r)
            elif typ == 'BoolProperty':
                boolv = bool(r.u8())
            elif typ == 'ByteProperty':
                ename = self.nm(r)
            start = r.p
            try:
                val = self.read_val(r, typ, size, sname, boolv, ename, strict)
            except Exception as ex:  # keep going on odd data
                if strict:
                    raise
                val = ('ERR', str(ex))
            r.p = start + size
            if aidx > 0 or name in out and False:
                out.setdefault(name, {})
                if not isinstance(out[name], dict) or 'idx' in out[name]:
                    out[name] = {}
                out[name][aidx] = val
            else:
                out[name] = val
        return out

    def read_val(self, r, typ, size, sname, boolv, ename, strict=False):
        if typ == 'IntProperty':
            return r.i32()
        if typ == 'FloatProperty':
            return r.f32()
        if typ == 'BoolProperty':
            return boolv
        if typ in ('ObjectProperty', 'InterfaceProperty', 'ClassProperty', 'ComponentProperty'):
            return ('obj', r.i32())
        if typ == 'NameProperty':
            return self.nm(r)
        if typ == 'StrProperty':
            return r.fstr()
        if typ == 'ByteProperty':
            if size >= 8 and ename and ename != 'None':
                return self.nm(r)
            return r.u8()
        if typ == 'ArrayProperty':
            n = r.i32()
            rest = size - 4
            if n == 0:
                return []
            if rest == 4 * n:
                return [('obj', r.i32()) for _ in range(n)]
            return ('rawarray', n, r.d[r.p:r.p + rest])
        if typ == 'StructProperty':
            if sname == 'Vector':
                return dict(X=r.f32(), Y=r.f32(), Z=r.f32())
            if sname == 'Rotator':
                return dict(Pitch=r.i32(), Yaw=r.i32(), Roll=r.i32())
            if sname == 'Color':
                b, g, rr, a = r.u8(), r.u8(), r.u8(), r.u8()
                return dict(R=rr, G=g, B=b, A=a)
            if sname == 'LinearColor':
                return dict(R=r.f32(), G=r.f32(), B=r.f32(), A=r.f32())
            if sname == 'Matrix':
                return [r.f32() for _ in range(16)]
            if sname in ('Plane', 'Quat'):
                return [r.f32() for _ in range(4)]
            if sname == 'Vector2D':
                return dict(X=r.f32(), Y=r.f32())
            if size == 0:
                return {}
            if sname in ATOMIC:
                return ('raw', r.d[r.p:r.p + size].hex())
            save = r.p
            try:
                return self.read_props(r, r.p + size, True)
            except Exception:
                r.p = save
                return ('raw', r.d[r.p:r.p + size].hex())
        return ('raw', r.d[r.p:r.p + size].hex() if size < 64 else '%d bytes' % size)
