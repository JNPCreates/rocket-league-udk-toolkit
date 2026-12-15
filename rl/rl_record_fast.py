"""Fast car-position recorder: one BakkesMod RCON connection, ~10 samples/s, then parse the RL log.
Usage: python Tools/rl_record_fast.py <seconds> <out.csv> <map package name>
Writes t,x,y,z for the live Car_Freeplay_TA in that map (archetype copies are filtered out)."""
import asyncio, os, re, sys, time
sys.path.insert(0, os.path.dirname(__file__))
import websockets
from rl_rcon import settings

LOG = os.path.join(os.environ['USERPROFILE'], 'Documents', 'My Games', 'Rocket League', 'TAGame', 'Logs', 'Launch.log')

async def record(seconds):
    pw, port = settings()
    async with websockets.connect(f'ws://127.0.0.1:{port}', open_timeout=5) as ws:
        await ws.send(f'rcon_password {pw}')
        await asyncio.wait_for(ws.recv(), 5)
        t0 = time.time()
        while time.time() - t0 < seconds:
            await ws.send('unreal_command "getall Car_Freeplay_TA Location"')
            await asyncio.sleep(0.1)

if __name__ == '__main__':
    secs, out = float(sys.argv[1]), sys.argv[2]
    pkg = sys.argv[3]
    start = os.path.getsize(LOG)
    asyncio.run(record(secs))
    time.sleep(1)
    with open(LOG, 'rb') as fh:
        fh.seek(start); txt = fh.read().decode('utf-8', 'replace')
    rows = re.findall(r'\[(\d+\.\d+)\] Log: \d+\) Car_Freeplay_TA ' + re.escape(pkg) +
                      r'\.TheWorld:PersistentLevel\.Car_Freeplay_TA_\d+\.Location = \(X=([-\d.]+),Y=([-\d.]+),Z=([-\d.]+)\)', txt)
    open(out, 'w').write('t,x,y,z\n' + '\n'.join(','.join(r) for r in rows))
    span = (float(rows[-1][0]) - float(rows[0][0])) if len(rows) > 1 else 0
    print(f'samples {len(rows)} over {span:.1f}s')
