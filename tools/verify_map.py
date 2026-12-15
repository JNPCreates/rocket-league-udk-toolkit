"""Check a SAVED map file (verification level 4). Works without UDK or Rocket League.

Usage: python -I tools/verify_map.py <map.udk> [--expect NAME ...] [--expect-file names.txt] [--prefix MM_ --min N]
                                     [--kismet-min N] [--buildpaths]
Checks:
- the file is a real map (not the ~129-byte empty package that OBJ SAVEPACKAGE writes for maps), has TheWorld/PersistentLevel;
- every --expect / --expect-file actor name exists; with --prefix, at least --min actors start with it;
- Main_Sequence exists and holds at least --kismet-min real sequence objects (events, actions, conditions, variables
  inside Main_Sequence; the Sequence containers themselves don't count);
- --buildpaths: navigation exists (PlayerStart/PathNode/Pylon objects present), a hint that BUILDPATHS ran before saving.
Exit code 0 = all checks passed, 1 = a check failed.
"""
import argparse, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'kismet'))
from upk import Package  # noqa: E402


def kismet_objects(objs):
    """objs: list of (name, class_name, outer_index) for exports 1..n. Returns how many Seq* objects (not Sequence
    containers) sit inside Main_Sequence, directly or in a subsequence."""
    def in_main(i):
        seen = set()
        while 0 < i <= len(objs) and i not in seen:
            seen.add(i)
            if objs[i - 1][0] == 'Main_Sequence':
                return True
            i = objs[i - 1][2]
        return False
    return sum(1 for name, cls, outer in objs
               if cls and cls.startswith('Seq') and cls not in ('Sequence', 'PrefabSequence') and in_main(outer))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('map'); ap.add_argument('--expect', nargs='*', default=[]); ap.add_argument('--expect-file')
    ap.add_argument('--prefix'); ap.add_argument('--min', type=int, default=1)
    ap.add_argument('--kismet-min', type=int, default=0); ap.add_argument('--buildpaths', action='store_true')
    a = ap.parse_args()
    fails = []
    def check(ok, msg):
        print(('  ok   ' if ok else '  FAIL ') + msg)
        if not ok: fails.append(msg)

    size = os.path.getsize(a.map)
    check(size > 10_000, f'file size {size:,} bytes (an empty save is ~129 bytes)')
    if size <= 10_000:
        return 1
    P = Package(a.map)
    names = {}
    for i, e in enumerate(P.exports, 1):
        names.setdefault(e['name'], []).append(P.class_name(i) if hasattr(P, 'class_name') else '?')
    check('TheWorld' in names and 'PersistentLevel' in names, 'map structure (TheWorld, PersistentLevel)')
    expect = list(a.expect)
    if a.expect_file:
        expect += [l.strip() for l in open(a.expect_file) if l.strip() and not l.startswith('#')]
    missing = [n for n in expect if n not in names]
    if expect:
        check(not missing, f'{len(expect) - len(missing)}/{len(expect)} expected actors present' + (f'; missing: {missing[:10]}' if missing else ''))
    if a.prefix:
        n = sum(1 for k in names if k.startswith(a.prefix))
        check(n >= a.min, f'{n} objects named {a.prefix}* (need >= {a.min})')
    seq = kismet_objects([(e['name'], P.class_name(i), e['outer']) for i, e in enumerate(P.exports, 1)])
    check('Main_Sequence' in names, 'Main_Sequence exists')
    if a.kismet_min:
        check(seq >= a.kismet_min, f'{seq} Kismet objects (need >= {a.kismet_min})')
    if a.buildpaths:
        nav = sum(1 for cls in names.values() for c in cls if c and ('PlayerStart' in c or c in ('PathNode', 'Pylon') or 'Pylon' in c))
        check(nav > 0, f'{nav} navigation actors (PlayerStart/PathNode/Pylon); run BUILDPATHS before saving for RL')
    print('PASS' if not fails else f'FAIL ({len(fails)})')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
