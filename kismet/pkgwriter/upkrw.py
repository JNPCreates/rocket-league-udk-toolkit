"""UE3 package reader + writer (UDK 2015, version 868, licensee 0, uncompressed).

Keeps every byte of a package so that parse -> write with no changes is byte-identical,
and lets callers add names/imports/exports and replace export data. On write all tables,
offsets, counts, depends map, thumbnail table, generations and header size are recomputed.
Inline bulk data offsets (absolute self-pointers inside export data) are re-patched when
export data moves.
Started from kismet/upk.py (read-only reader).
"""
import struct

TAG = 0x9E2A83C1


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

    def raw(self, n):
        v = bytes(self.d[self.p:self.p + n]); self.p += n; return v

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

    def fstr_raw(self):
        """Raw bytes of an FString (length prefix included), for exact round trip."""
        s = self.p
        n = self.i32()
        self.p += n if n >= 0 else -2 * n
        return bytes(self.d[s:self.p])


class Writer:
    def __init__(self):
        self.b = bytearray()

    def i32(self, v): self.b += struct.pack('<i', v)
    def u32(self, v): self.b += struct.pack('<I', v)
    def u16(self, v): self.b += struct.pack('<H', v)
    def u64(self, v): self.b += struct.pack('<Q', v)
    def f32(self, v): self.b += struct.pack('<f', v)
    def u8(self, v): self.b.append(v & 0xFF)
    def raw(self, v): self.b += v

    def fstr(self, s):
        if s == '':
            self.i32(0); return
        try:
            enc = s.encode('latin-1')
            if all(c < 128 for c in enc):
                self.i32(len(enc) + 1); self.b += enc + b'\0'; return
        except UnicodeEncodeError:
            pass
        enc = s.encode('utf-16-le')
        self.i32(-(len(enc) // 2 + 1)); self.b += enc + b'\0\0'

    def pos(self):
        return len(self.b)


def fstr_bytes(s):
    w = Writer(); w.fstr(s); return bytes(w.b)


def split_name(s):
    """'Foo_12' -> ('Foo', 13) like UE3 FName; 'Foo' -> ('Foo', 0). No split for leading zeros."""
    i = len(s)
    while i > 0 and s[i - 1].isdigit():
        i -= 1
    if 0 < i < len(s) and s[i - 1] == '_':
        digits = s[i:]
        if not (len(digits) > 1 and digits[0] == '0') and len(digits) < 10:
            return s[:i - 1], int(digits) + 1
    return s, 0


def join_name(base, num):
    return base if num == 0 else '%s_%d' % (base, num - 1)


class Package:
    def __init__(self, path=None, data=None):
        if data is None:
            with open(path, 'rb') as f:
                data = f.read()
        self.path = path
        self.d = data
        self._parse()

    # ------------------------------------------------------------------ parse
    def _parse(self):
        d = self.d
        r = Reader(d)
        if r.u32() != TAG:
            raise ValueError('not a UE3 package')
        self.version = r.u16(); self.licensee = r.u16()
        if self.licensee != 0:
            raise ValueError('only licensee 0 (UDK) packages supported, got %d' % self.licensee)
        self.header_size = r.i32()
        self.folder_raw = r.fstr_raw()
        self.pkg_flags = r.u32()
        nc, no = r.i32(), r.i32()
        ec, eo = r.i32(), r.i32()
        ic, io_ = r.i32(), r.i32()
        self.dep_off = r.i32()
        self.ieg_off = r.i32(); self.ig_count = r.i32(); self.eg_count = r.i32()
        self.thumb_off = r.i32()
        self.guid = r.raw(16)
        gc = r.i32()
        self.generations = [[r.i32(), r.i32(), r.i32()] for _ in range(gc)]
        self.engine_ver = r.u32(); self.cooker_ver = r.u32()
        self.compression = r.u32()
        cc = r.i32()
        if self.compression or cc:
            raise ValueError('compressed packages not supported')
        # PackageSource, AdditionalPackagesToCook, TextureAllocations: kept raw up to the name table
        self.summary_tail = bytes(d[r.p:no])
        # names
        r = Reader(d, no)
        self.names = []       # list of [str, flags(u64), raw fstring bytes]
        for _ in range(nc):
            raw = r.fstr_raw()
            s = Reader(raw).fstr()
            self.names.append([s, r.u64(), raw])
        if r.p != io_:
            raise ValueError('unexpected gap after name table')
        # imports
        self.imports = []
        for _ in range(ic):
            im = dict(cpkg=(r.i32(), r.i32()), cname=(r.i32(), r.i32()), outer=r.i32(), name=(r.i32(), r.i32()))
            self.imports.append(im)
        if r.p != eo:
            raise ValueError('unexpected gap after import table')
        self.exports = []
        for _ in range(ec):
            e = dict(cls=r.i32(), super=r.i32(), outer=r.i32(), name=(r.i32(), r.i32()), arch=r.i32(),
                     flags=r.u64(), size=r.i32(), offset=r.i32())
            e['eflags'] = r.u32()
            n = r.i32(); e['gen_net'] = [r.i32() for _ in range(n)]
            e['pguid'] = r.raw(16)
            e['pflags'] = r.u32()
            self.exports.append(e)
        if r.p != self.dep_off:
            raise ValueError('unexpected gap after export table')
        self.depends = []
        for _ in range(ec):
            n = r.i32(); self.depends.append([r.i32() for _ in range(n)])
        self.dep_end = r.p
        # rest of header: import/export guids + thumbnail data + thumbnail table
        self.header_rest = bytes(d[r.p:self.header_size])
        if self.ieg_off != self.dep_end:
            raise ValueError('import/export guid offset %d != depends end %d' % (self.ieg_off, self.dep_end))
        self.thumbs = None
        if self.thumb_off:
            tr = Reader(d, self.thumb_off)
            cnt = tr.i32(); self.thumbs = []
            for _ in range(cnt):
                cls_raw = tr.fstr_raw(); path_raw = tr.fstr_raw(); off_pos = tr.p; off = tr.i32()
                self.thumbs.append((off_pos, off))
            if tr.p != self.header_size:
                raise ValueError('thumbnail table does not end at header end')
        # export data, in file order
        self.order = sorted(range(len(self.exports)), key=lambda i: self.exports[i]['offset'])
        pos = self.header_size
        self.data = [None] * len(self.exports)
        self.bulk = [None] * len(self.exports)
        for i in self.order:
            e = self.exports[i]
            if e['size'] == 0:
                self.data[i] = b''
                continue
            if e['offset'] != pos:
                raise ValueError('export %d data not contiguous (%d != %d)' % (i + 1, e['offset'], pos))
            self.data[i] = bytes(d[pos:pos + e['size']])
            pos += e['size']
        self.trailer = bytes(d[pos:])
        self._index_names()

    def _index_names(self):
        self.name_idx = {}
        for i, n in enumerate(self.names):
            self.name_idx.setdefault(n[0], i)

    def find_bulk(self, i):
        """Relative positions in export i's data of inline bulk-data offset fields (absolute self pointers)."""
        if self.bulk[i] is None:
            e = self.exports[i]; b = self.data[i]; base = e['offset']; out = []
            for q in range(12, len(b) - 3):
                v = struct.unpack_from('<i', b, q)[0]
                if v == base + q + 4:
                    size_on_disk = struct.unpack_from('<i', b, q - 4)[0]
                    if 0 <= size_on_disk <= len(b) - q - 4:
                        out.append(q)
            self.bulk[i] = out
        return self.bulk[i]

    # ------------------------------------------------------------------ names
    def name_str(self, fn):
        i, n = fn
        return join_name(self.names[i][0], n)

    def fname(self, s, add=True):
        """str -> (index, number); adds the base name to the table if missing."""
        base, num = split_name(s)
        if base not in self.name_idx:
            if not add:
                raise KeyError(base)
            self.names.append([base, 0x0007001000000000, fstr_bytes(base)])
            self.name_idx[base] = len(self.names) - 1
        return (self.name_idx[base], num)

    # ------------------------------------------------------------------ objects
    def obj_name(self, idx):
        if idx == 0:
            return None
        if idx > 0:
            return self.name_str(self.exports[idx - 1]['name'])
        return self.name_str(self.imports[-idx - 1]['name'])

    def obj_class(self, idx):
        if idx > 0:
            c = self.exports[idx - 1]['cls']
            return self.obj_name(c) if c else 'Class'
        if idx < 0:
            return self.name_str(self.imports[-idx - 1]['cname'])
        return None

    def obj_path(self, idx):
        """Dotted path of an object (imports start with their package name)."""
        parts = []
        while idx:
            if idx > 0:
                e = self.exports[idx - 1]; parts.append(self.name_str(e['name'])); idx = e['outer']
            else:
                e = self.imports[-idx - 1]; parts.append(self.name_str(e['name'])); idx = e['outer']
        return '.'.join(reversed(parts))

    def find_import(self, path, cls=None):
        for i in range(len(self.imports)):
            if self.obj_path(-(i + 1)) .lower() == path.lower() and (cls is None or self.obj_class(-(i + 1)).lower() == cls.lower()):
                return -(i + 1)
        return 0

    def find_export(self, name, cls=None, outer=None):
        hits = []
        for i, e in enumerate(self.exports):
            if self.name_str(e['name']).lower() == name.lower():
                if cls and self.obj_class(i + 1).lower() != cls.lower():
                    continue
                if outer is not None and e['outer'] != outer:
                    continue
                hits.append(i + 1)
        return hits

    def add_import(self, class_package, class_name, outer, name):
        im = dict(cpkg=self.fname(class_package), cname=self.fname(class_name), outer=outer, name=self.fname(name))
        self.imports.append(im)
        return -len(self.imports)

    def ensure_import(self, path, cls, class_package='Core'):
        """Find or create an import by dotted path ('Engine.SeqAct_Teleport'), creating outers as Core.Package."""
        idx = self.find_import(path, cls)
        if idx:
            return idx
        parts = path.split('.')
        outer = 0
        if len(parts) > 1:
            outer = self.ensure_import('.'.join(parts[:-1]), 'Package', 'Core')
        return self.add_import(class_package, cls, outer, parts[-1])

    def add_export(self, cls, outer, name, flags, data, arch=0, super_=0, eflags=0, pflags=0, depends=()):
        e = dict(cls=cls, super=super_, outer=outer, name=self.fname(name), arch=arch, flags=flags,
                 size=len(data), offset=0, eflags=eflags, gen_net=[], pguid=b'\0' * 16, pflags=pflags)
        self.exports.append(e)
        self.data.append(bytes(data))
        self.bulk.append([])
        self.depends.append(list(depends))
        self.order.append(len(self.exports) - 1)
        return len(self.exports)

    def set_data(self, idx, data):
        i = idx - 1
        if self.find_bulk(i):
            raise ValueError('refusing to replace data of export %d with bulk data' % idx)
        self.data[i] = bytes(data)

    # ------------------------------------------------------------------ write
    def write(self):
        n_names, n_imp, n_exp = len(self.names), len(self.imports), len(self.exports)
        # bulk positions must be found against the ORIGINAL offsets, before they change
        for i in range(n_exp):
            if self.exports[i]['size'] and self.data[i] is not None and self.exports[i]['offset']:
                self.find_bulk(i)
        gens = [list(g) for g in self.generations]
        if gens:
            gens[-1] = [n_exp, n_names, n_exp if gens[-1][2] == gens[-1][0] else gens[-1][2]]

        def summary(header_size, no, eo, io_, dep, ieg, thumb):
            w = Writer()
            w.u32(TAG); w.u16(self.version); w.u16(self.licensee); w.i32(header_size)
            w.raw(self.folder_raw); w.u32(self.pkg_flags)
            w.i32(n_names); w.i32(no); w.i32(n_exp); w.i32(eo); w.i32(n_imp); w.i32(io_)
            w.i32(dep); w.i32(ieg); w.i32(self.ig_count); w.i32(self.eg_count); w.i32(thumb)
            w.raw(self.guid)
            w.i32(len(gens))
            for g in gens:
                w.i32(g[0]); w.i32(g[1]); w.i32(g[2])
            w.u32(self.engine_ver); w.u32(self.cooker_ver); w.u32(self.compression); w.i32(0)
            w.raw(self.summary_tail)
            return w.b

        sumlen = len(summary(0, 0, 0, 0, 0, 0, 0))
        w = Writer()
        no = sumlen
        for s, fl, raw in self.names:
            w.raw(raw); w.u64(fl)
        io_ = no + w.pos()
        for im in self.imports:
            w.i32(im['cpkg'][0]); w.i32(im['cpkg'][1]); w.i32(im['cname'][0]); w.i32(im['cname'][1])
            w.i32(im['outer']); w.i32(im['name'][0]); w.i32(im['name'][1])
        eo = no + w.pos()
        exp_table_start = w.pos()
        ent_pos = []
        for e in self.exports:
            ent_pos.append(w.pos())
            w.i32(e['cls']); w.i32(e['super']); w.i32(e['outer']); w.i32(e['name'][0]); w.i32(e['name'][1])
            w.i32(e['arch']); w.u64(e['flags']); w.i32(0); w.i32(0)
            w.u32(e['eflags']); w.i32(len(e['gen_net']))
            for g in e['gen_net']:
                w.i32(g)
            w.raw(e['pguid']); w.u32(e['pflags'])
        dep = no + w.pos()
        for dl in self.depends:
            w.i32(len(dl))
            for x in dl:
                w.i32(x)
        ieg = no + w.pos()
        shift = ieg - self.dep_end
        rest = bytearray(self.header_rest)
        thumb = 0
        if self.thumbs is not None:
            thumb = self.thumb_off + shift
            for off_pos, off in self.thumbs:
                struct.pack_into('<i', rest, off_pos - self.dep_end, off + shift)
        w.raw(rest)
        header_size = no + w.pos()
        out = bytearray(summary(header_size, no, eo, io_, dep, ieg, thumb))
        out += w.b
        # export data in original file order, new exports appended
        pos = header_size
        new_off = [0] * n_exp
        blobs = []
        for i in self.order:
            b = self.data[i]
            if not b:
                new_off[i] = pos
                continue
            new_off[i] = pos
            bulk = self.bulk[i] or []
            if bulk:
                b = bytearray(b)
                for q in bulk:
                    struct.pack_into('<i', b, q, pos + q + 4)
                b = bytes(b)
            blobs.append(b)
            pos += len(b)
        for i, e in enumerate(self.exports):
            p = sumlen + ent_pos[i] + 32
            struct.pack_into('<ii', out, p, len(self.data[i]), new_off[i])
        for b in blobs:
            out += b
        out += self.trailer
        return bytes(out)

    def save(self, path):
        data = self.write()
        with open(path, 'wb') as f:
            f.write(data)
        return data
