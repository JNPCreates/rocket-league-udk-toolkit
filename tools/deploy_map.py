"""Copy a finished map into Rocket League's mods folder safely, with versioned builds and rollback.

Usage:
  python -I tools/deploy_map.py <built_map.udk> <MapName> [--project projects/<MapName>] [--keep 10]
  python -I tools/deploy_map.py --mark-good <MapName>   after the deployed build passed testing (level 5 or 6)
  python -I tools/deploy_map.py --rollback <MapName>    put the last good build back (or the build before this one)

Deploy order: 1 check the new file (verify_map.py)  2 back up the currently deployed map  3 store the new build
4 replace the deployed file atomically (temp file + rename, so the game never sees half a file)  5 check the deployed
file (same bytes, passes verify_map)  6 delete old builds, never the last good one.
- The destination is ALWAYS <RL_COOKED>/mods/<MapName>/<MapName>.upk. Any other path is refused.
- Builds live in <project>/builds (default projects/<MapName>/builds, created if missing). LAST_GOOD.txt there names
  the last build marked good.
"""
import argparse, datetime, glob, hashlib, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def verify(path):
    r = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'verify_map.py'), path], capture_output=True, text=True)
    return r.returncode == 0, r.stdout.strip()


def dest_for(name):
    cooked = os.environ.get('RL_COOKED')
    if not cooked or not os.path.isdir(cooked) or os.path.basename(os.path.normpath(cooked)).lower() != 'cookedpcconsole':
        raise SystemExit('Set RL_COOKED to the TAGame\\CookedPCConsole folder.')
    mods = os.path.realpath(os.path.join(cooked, 'mods'))
    dst = os.path.realpath(os.path.join(mods, name, name + '.upk'))
    if os.path.dirname(os.path.dirname(dst)) != mods:
        raise SystemExit(f'refusing destination outside mods: {dst}')
    return dst


def stamp():
    return f'{datetime.datetime.now():%Y%m%d_%H%M%S_%f}'[:-3]


def last_good(bdir):
    p = os.path.join(bdir, 'LAST_GOOD.txt')
    if os.path.exists(p):
        f = os.path.join(bdir, Path(p).read_text(encoding='utf-8').split()[0])
        return f if os.path.exists(f) else None
    return None


def find_build(bdir, name, digest):
    for f in sorted(glob.glob(os.path.join(bdir, name + '_*.upk')), reverse=True):
        if os.path.getsize(f) and sha(f) == digest:
            return f
    return None


def install(src, dst):
    """Steps 4 and 5: atomic replace, then confirm the deployed bytes and structure."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + '.deploying'
    shutil.copyfile(src, tmp)
    try:
        os.replace(tmp, dst)
    except PermissionError:
        os.remove(tmp)
        raise SystemExit(f'{dst} is in use (is the map loaded in Rocket League? load another map first). Nothing changed.')
    ok, out = verify(dst)
    if sha(dst) != sha(src) or not ok:
        raise SystemExit(f'deployed file check FAILED:\n{out}')
    print('deployed and checked', dst)


def cleanup(bdir, name, keep):
    good = last_good(bdir)
    builds = sorted(glob.glob(os.path.join(bdir, name + '_*.upk')))
    for f in builds[:-keep] if keep > 0 else []:
        if good and os.path.samefile(f, good):
            continue
        os.remove(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('args', nargs='+', help='<built_map.udk> <MapName>, or <MapName> with --mark-good/--rollback')
    ap.add_argument('--project'); ap.add_argument('--keep', type=int, default=10)
    ap.add_argument('--mark-good', action='store_true'); ap.add_argument('--rollback', action='store_true')
    a = ap.parse_args()
    name = a.args[-1]
    if not re.fullmatch(r'[A-Za-z0-9_]+', name):
        raise SystemExit('map name: letters, digits and _ only')
    dst = dest_for(name)
    bdir = os.path.join(a.project or os.path.join(HERE, '..', 'projects', name), 'builds')
    os.makedirs(bdir, exist_ok=True)

    if a.mark_good:
        if not os.path.exists(dst):
            raise SystemExit(f'nothing deployed at {dst}')
        b = find_build(bdir, name, sha(dst))
        if not b:   # deployed by hand: store it so it can be restored
            b = os.path.join(bdir, f'{name}_{stamp()}.upk'); shutil.copyfile(dst, b)
        Path(bdir, 'LAST_GOOD.txt').write_text(os.path.basename(b) + '\n', encoding='utf-8')
        print('last good build:', b); return

    if a.rollback:
        cur = sha(dst) if os.path.exists(dst) else None
        good = last_good(bdir)
        if good and sha(good) == cur:
            raise SystemExit('the deployed map already is the last good build')
        if not good:   # fall back to the newest build that differs from what's deployed
            good = next((f for f in sorted(glob.glob(os.path.join(bdir, name + '_*.upk')), reverse=True) if sha(f) != cur), None)
        if not good:
            raise SystemExit('no earlier build to roll back to')
        install(good, dst); print('rolled back to', good); return

    if len(a.args) != 2:
        raise SystemExit('usage: deploy_map.py <built_map.udk> <MapName>')
    src = a.args[0]
    ok, out = verify(src)                                   # 1 check the new build
    print(out)
    if not ok:
        raise SystemExit('saved-file check failed; not deploying')
    new_sha = sha(src)
    if os.path.exists(dst):                                 # 2 back up what's deployed now
        cur = sha(dst)
        if cur == new_sha:
            print('already deployed (same bytes)'); return
        if not find_build(bdir, name, cur):
            prev = os.path.join(bdir, f'{name}_{stamp()}_previous.upk')
            shutil.copyfile(dst, prev); print('backed up the deployed map to', prev)
    ver = os.path.join(bdir, f'{name}_{stamp()}.upk')      # 3 store the new build
    shutil.copyfile(src, ver); print('versioned build', ver)
    install(ver, dst)                                       # 4 + 5
    cleanup(bdir, name, a.keep)                             # 6
    print('If it tests well in game: deploy_map.py --mark-good', name)


if __name__ == '__main__':
    main()
