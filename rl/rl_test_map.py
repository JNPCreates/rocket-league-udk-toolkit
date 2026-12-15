"""Automated in-game load test: load a workshop map via BakkesMod RCON, wait, then read Rocket League's log.
PASS = map loaded and no 'FellOutOfWorld' (ball/car stayed on the field).

Usage: python rl/rl_test_map.py <MapName> [seconds] [--flush <OtherMapName>]
Needs: Rocket League running without anti-cheat, BakkesMod injected with RCON enabled, and the map at
       <RL_COOKED>/mods/<MapName>/<MapName>.upk.
Set RL_COOKED to your TAGame/CookedPCConsole folder (default: the Epic install path below).
--flush: Rocket League caches a same-named map package, so reloading right after replacing the file can test the
         OLD version. Loading a different workshop map first avoids that.
"""
import os, subprocess, sys, time

COOKED = os.environ.get('RL_COOKED', r'C:\Program Files\Epic Games\rocketleague\TAGame\CookedPCConsole')
LOG = os.path.join(os.environ['USERPROFILE'], 'Documents', 'My Games', 'Rocket League', 'TAGame', 'Logs', 'Launch.log')
RCON = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rl_rcon.py')


def upk(name):
    return os.path.join(COOKED, 'mods', name, name + '.upk')


def load(name):
    subprocess.run([sys.executable, RCON, f'load_workshop "{upk(name)}"'], check=True, capture_output=True)


def main(argv):
    flush = None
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
    loaded = 'LoadMap:' in new and name in new
    fell = new.count('Ball_TA:FellOutOfWorld')
    physmat = new.count("Accessed None 'PhysMat'")
    fails = [l for l in new.splitlines() if 'Failed to load' in l][:5]
    print(f'{name}: loaded={loaded} fell_out_of_world={fell} physmat_none={physmat} -> {"PASS" if loaded and fell == 0 else "FAIL"}')
    for l in fails:
        print('  ', l[:160])
    return 0 if loaded and fell == 0 else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
