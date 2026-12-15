"""Parser for Kismet clipboard text (Begin Object Class=X Name=Y ... End Object) into generic value trees.

Node forms returned by parse_value:
  ('list', [items])        items are ('kv', key, index_or_None, node) or a bare node
  ('str', text)            "quoted"
  ('ref', cls, path)       Class'Path'
  ('atom', text)           bare token (number, bool, name, enum, None)
"""
import re


class T3DObject:
    def __init__(self, cls, name, line):
        self.cls, self.name, self.line = cls, name, line
        self.props = []   # (key, index or None, node, line_no)


def parse_file(path):
    with open(path, 'r', encoding='utf-8-sig') as f:
        lines = f.read().splitlines()
    objs = []
    cur = None
    for n, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s or s.startswith('//') or s.startswith(';'):
            continue
        low = s.lower()
        if low.startswith('begin object'):
            if cur is not None:
                raise ValueError('line %d: nested Begin Object not supported' % n)
            kv = dict((m.group(1).lower(), m.group(2)) for m in re.finditer(r'(\w+)=(\S+)', s))
            if 'class' not in kv or 'name' not in kv:
                raise ValueError('line %d: Begin Object needs Class= and Name=' % n)
            cur = T3DObject(kv['class'], kv['name'], n)
            continue
        if low.startswith('end object'):
            objs.append(cur); cur = None
            continue
        if cur is None:
            raise ValueError('line %d: text outside Begin/End Object: %s' % (n, s))
        m = re.match(r'(\w+)(?:\((\d+)\)|\[(\d+)\])?\s*=(.*)$', s)
        if not m:
            raise ValueError('line %d: cannot parse %s' % (n, s))
        idx = m.group(2) or m.group(3)
        node, end = parse_value(m.group(4).strip(), 0)
        cur.props.append((m.group(1), int(idx) if idx is not None else None, node, n))
    if cur is not None:
        raise ValueError('missing End Object for %s' % cur.name)
    return objs


def parse_value(s, i):
    while i < len(s) and s[i] == ' ':
        i += 1
    if i >= len(s):
        return ('atom', ''), i
    c = s[i]
    if c == '(':
        i += 1; items = []
        while True:
            while i < len(s) and s[i] in ' ':
                i += 1
            if i < len(s) and s[i] == ')':
                return ('list', items), i + 1
            m = re.compile(r'(\w+)(?:\((\d+)\)|\[(\d+)\])?\s*=').match(s, i)
            if m and not (i < len(s) and s[i] in '("'):
                idx = m.group(2) or m.group(3)
                val, i = parse_value(s, m.end())
                items.append(('kv', m.group(1), int(idx) if idx is not None else None, val))
            else:
                val, i = parse_value(s, i)
                items.append(val)
            while i < len(s) and s[i] == ' ':
                i += 1
            if i < len(s) and s[i] == ',':
                i += 1; continue
            if i < len(s) and s[i] == ')':
                return ('list', items), i + 1
            raise ValueError('bad struct/array text near: %s' % s[i:i + 40])
    if c == '"':
        j = i + 1; out = []
        while j < len(s) and s[j] != '"':
            if s[j] == '\\' and j + 1 < len(s):
                j += 1
            out.append(s[j]); j += 1
        return ('str', ''.join(out)), j + 1
    j = i
    while j < len(s) and s[j] not in ',)':
        if s[j] == "'":
            k = s.index("'", j + 1)
            return ('ref', s[i:j], s[j + 1:k]), k + 1
        j += 1
    return ('atom', s[i:j].strip()), j
