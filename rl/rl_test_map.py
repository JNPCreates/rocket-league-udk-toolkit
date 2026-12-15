"""Automated in-game load test: load a workshop map via BakkesMod RCON, wait, then read Rocket League's log.
This is verification level 5 (Rocket League loads the map without errors). It does NOT prove that gameplay works:
scoring, Kismet logic and invisible collision need level 6 (drive it: rl_record_fast.py, winshot.ps1) or a playtest.
FAIL if: the map didn't load, anything FellOutOfWorld (ball or car), "Accessed None 'PhysMat'" (collision without a
physical material), or "Failed to load" lines (missing assets) that aren't in --ignore.

Usage: python rl/rl_test_map.py <MapName> [seconds] [--flush <OtherMapName>] [--ignore TEXT ...]
Needs: Rocket League running without anti-cheat, BakkesMod injected with RCON enabled, and the map at
       <RL_COOKED>/mods/<MapName>/<MapName>.upk.
Set RL_COOKED to your TAGame/CookedPCConsole folder (default: the Epic install path below).
--flush: Rocket League caches a same-named map package, so reloading right after replacing the file can test the
         OLD version. Loading a different workshop map first avoids that.
"""
import os, re, subprocess, sys, time

COOKED = os.environ.get('RL_COOKED', r'C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole')
LOG = os.path.join(os.environ['USERPROFILE'], 'Documents', 'My Games', 'Rocket League', 'TAGame', 'Logs', 'Launch.log')
RCON = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rl_rcon.py')


def upk(name):
    return os.path.join(COOKED, 'mods', name, name + '.upk')


def load(name):
    subprocess.run([sys.executable, RCON, f'load_workshop "{upk(name)}"'], check=True, capture_output=True)


def loaded_map(log_text):
    """Package name of the LAST map loaded in this log text (None if no LoadMap line)."""
    maps = re.findall(r'LoadMap:\s*([^?\r\n]+)', log_text)
    return os.path.splitext(os.path.basename(maps[-1].strip().replace('\\', '/')))[0] if maps else None


def analyze(log_text, name, ignore=()):
    """Judge the log written after load_workshop. Returns (ok, details dict, lines worth showing)."""
    lines = log_text.splitlines()
    got = loaded_map(log_text)
    fell = [l for l in lines if 'FellOutOfWorld' in l]
    physmat = sum(1 for l in lines if "Accessed None 'PhysMat'" in l)
    missing = [l for l in lines if 'Failed to load' in l and not any(x in l for x in ignore)]
    loaded = got is not None and got.lower() == name.lower()
    ok = loaded and not fell and not physmat and not missing
    return ok, dict(loaded_map=got, fell_out_of_world=len(fell), physmat_none=physmat, failed_loads=len(missing)), fell[:3] + missing[:8]


def main(argv):
    flush = None; ignore = []
    if '--ignore' in argv:
        i = argv.index('--ignore'); j = i + 1
        while j < len(argv) and not argv[j].startswith('--'): ignore.append(argv[j]); j += 1
        del argv[i:j]
    if '--flush' in argv:
        i = argv.index('--flush'); flush = argv[i + 1]; del argv[i:i + 2]
    if not argv:
        print(__doc__); return 2
    name = argv[0]; wait = float(argv[1]) if len(argv) > 1 else 20
    if not os.path.exists(upk(name)):
        print('not found:', upk(name)); return 2
    if flush:
        load(flush); time.sleep(8)
    start = os.path.getsize(LOG)
    load(name)
    time.sleep(wait)
    with open(LOG, 'rb') as fh:
        fh.seek(start); new = fh.read().decode('utf-8', 'replace')
    ok, d, show = analyze(new, name, ignore)
    print(f'{name}: ' + ' '.join(f'{k}={v}' for k, v in d.items()) + f' -> {"PASS (level 5)" if ok else "FAIL"}')
    if d['loaded_map'] and d['loaded_map'].lower() != name.lower():
        print(f'   the game loaded {d["loaded_map"]}, not {name}')
    for l in show:
        print('  ', l.strip()[:160])
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
