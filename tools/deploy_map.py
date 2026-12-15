"""Copy a finished map into Rocket League's mods folder safely, keeping versioned builds.

Usage: python -I tools/deploy_map.py <built_map.udk> <MapName> [--project projects/<MapName>] [--keep 10]
- The destination is ALWAYS <RL_COOKED>/mods/<MapName>/<MapName>.upk. Any other path is refused, so stock game
  files can't be overwritten.
- Before copying, runs the basic saved-file check (size, map structure). An empty or broken save is never deployed.
- Every deployed build is also stored as <project>/builds/<MapName>_<timestamp>.upk (the newest --keep are kept), so the
  last working build can always be restored: copy it back with this script.
"""
import argparse, datetime, glob, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src'); ap.add_argument('name'); ap.add_argument('--project'); ap.add_argument('--keep', type=int, default=10)
    a = ap.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_]+', a.name):
        raise SystemExit('map name: letters, digits and _ only')
    cooked = os.environ.get('RL_COOKED')
    if not cooked or not os.path.isdir(cooked) or os.path.basename(os.path.normpath(cooked)).lower() != 'cookedpcconsole':
        raise SystemExit('Set RL_COOKED to the TAGame\\CookedPCConsole folder.')
    mods = os.path.realpath(os.path.join(cooked, 'mods'))
    dst = os.path.realpath(os.path.join(mods, a.name, a.name + '.upk'))
    if os.path.dirname(os.path.dirname(dst)) != mods:
        raise SystemExit(f'refusing destination outside mods: {dst}')
    r = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'verify_map.py'), a.src], capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode:
        raise SystemExit('saved-file check failed; not deploying')
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(a.src, dst)
    print('deployed', dst)
    proj = a.project or os.path.join(HERE, '..', 'projects', a.name)
    if os.path.isdir(proj):
        bdir = os.path.join(proj, 'builds'); os.makedirs(bdir, exist_ok=True)
        ver = os.path.join(bdir, f'{a.name}_{datetime.datetime.now():%Y%m%d_%H%M%S}.upk')
        shutil.copyfile(a.src, ver); print('versioned build', ver)
        old = sorted(glob.glob(os.path.join(bdir, a.name + '_*.upk')))[:-a.keep]
        for f in old:
            os.remove(f)
    else:
        print('(no project folder: versioned copy skipped)')


if __name__ == '__main__':
    main()
