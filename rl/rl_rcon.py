"""Send commands to Rocket League through the BakkesMod RCON plugin (localhost only).
Usage: python Tools/rl_rcon.py "command 1" ["command 2" ...]
Reads the RCON port/password from BakkesMod's config.cfg (the password is never printed)."""
import asyncio, os, re, sys
import websockets

CFG = os.path.join(os.environ['APPDATA'], 'bakkesmod', 'bakkesmod', 'cfg', 'config.cfg')

def settings():
    txt = open(CFG, encoding='utf-8', errors='replace').read()
    pw = re.search(r'^rcon_password "([^"]*)"', txt, re.M).group(1)
    port = re.search(r'^rcon_port "(\d+)"', txt, re.M).group(1)
    return pw, int(port)

async def run(cmds):
    pw, port = settings()
    async with websockets.connect(f'ws://127.0.0.1:{port}', open_timeout=5) as ws:
        await ws.send(f'rcon_password {pw}')
        auth = await asyncio.wait_for(ws.recv(), 5)
        print('auth:', auth)
        if auth != 'authyes':
            return 1
        for c in cmds:
            await ws.send(c)
            try:
                reply = await asyncio.wait_for(ws.recv(), 3)
            except asyncio.TimeoutError:
                reply = '(no reply)'
            print(f'> {c}\n  {reply}')
    return 0

if __name__ == '__main__':
    sys.exit(asyncio.run(run(sys.argv[1:])))
