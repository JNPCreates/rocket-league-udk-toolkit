"""Regression tests for the toolkit's safety checks. No UDK or Rocket League needed.
Run: python -m unittest discover -s tests -v
"""
import importlib.util, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))


def load(rel, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


rl_test_map = load('rl/rl_test_map.py', 'rl_test_map')
verify_map = load('tools/verify_map.py', 'verify_map')
deploy_map = load('tools/deploy_map.py', 'deploy_map')

LOAD = r'[0305.38] Log: LoadMap: C:\RL\TAGame\CookedPCConsole\mods\{0}\{0}.upk?Game=TAGame.GameInfo_Soccar_TA?Workshop'


class LoadTest(unittest.TestCase):
    def ok(self, log, name='SkeeBall', ignore=()):
        return rl_test_map.analyze(log, name, ignore)[0]

    def test_correct_map(self):
        self.assertTrue(self.ok(LOAD.format('SkeeBall')))

    def test_other_map_loaded_name_elsewhere(self):
        self.assertFalse(self.ok(LOAD.format('Other') + '\nLog: something about SkeeBall'))

    def test_similar_name(self):
        self.assertFalse(self.ok(LOAD.format('SkeeBall_Old')))

    def test_last_load_counts(self):
        self.assertFalse(self.ok(LOAD.format('SkeeBall') + '\n' + LOAD.format('Other')))

    def test_no_load(self):
        self.assertFalse(self.ok('Log: nothing'))

    def test_fell_out_of_world(self):
        self.assertFalse(self.ok(LOAD.format('SkeeBall') + '\nCar_TA FellOutOfWorld'))

    def test_physmat(self):
        self.assertFalse(self.ok(LOAD.format('SkeeBall') + "\nAccessed None 'PhysMat'"))

    def test_missing_asset_and_ignore(self):
        log = LOAD.format('SkeeBall') + '\nWarning: Failed to load Texture2D Foo.Bar'
        self.assertFalse(self.ok(log))
        self.assertTrue(self.ok(log, ignore=['Foo.Bar']))


class KismetCount(unittest.TestCase):
    # (name, class, outer index); indexes are 1-based like package exports
    def test_empty_main_sequence(self):
        self.assertEqual(verify_map.kismet_objects([('TheWorld', 'World', 0), ('Main_Sequence', 'Sequence', 1)]), 0)

    def test_objects_and_subsequences(self):
        objs = [('TheWorld', 'World', 0), ('Main_Sequence', 'Sequence', 1), ('SeqEvent_Touch_0', 'SeqEvent_Touch', 2),
                ('Sub', 'Sequence', 2), ('SeqAct_Log_0', 'SeqAct_Log', 4), ('Stray', 'SeqAct_Log', 1)]
        self.assertEqual(verify_map.kismet_objects(objs), 2)   # containers and objects outside Main_Sequence don't count


class Deploy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cooked = os.path.join(self.tmp, 'TAGame', 'CookedPCConsole'); os.makedirs(self.cooked)
        self.proj = os.path.join(self.tmp, 'proj')
        self.env = mock.patch.dict(os.environ, {'RL_COOKED': self.cooked})
        self.env.start()
        # the real map check needs a real UDK package; here anything non-empty counts as a valid map
        self.v = mock.patch.object(deploy_map, 'verify', lambda p: (os.path.getsize(p) > 0, 'checked'))
        self.v.start()

    def tearDown(self):
        self.v.stop(); self.env.stop(); shutil.rmtree(self.tmp)

    def src(self, data):
        p = os.path.join(self.tmp, 'build.udk'); Path(p).write_bytes(data); return p

    def run_deploy(self, *args):
        with mock.patch.object(sys, 'argv', ['deploy_map.py', *args, '--project', self.proj, '--keep', '2']), \
             mock.patch('builtins.print'):
            deploy_map.main()

    def deployed(self):
        return Path(self.cooked, 'mods', 'Map', 'Map.upk').read_bytes()

    def builds(self):
        return sorted(f for f in os.listdir(os.path.join(self.proj, 'builds')) if f.endswith('.upk'))

    def test_bad_name_refused(self):
        with self.assertRaises(SystemExit):
            self.run_deploy(self.src(b'x'), '..\\Evil')

    def test_broken_build_refused_and_old_kept(self):
        self.run_deploy(self.src(b'v1'), 'Map')
        with self.assertRaises(SystemExit):
            self.run_deploy(self.src(b''), 'Map')
        self.assertEqual(self.deployed(), b'v1')

    def test_backup_before_overwrite(self):
        os.makedirs(os.path.join(self.cooked, 'mods', 'Map'))
        Path(self.cooked, 'mods', 'Map', 'Map.upk').write_bytes(b'by hand')
        self.run_deploy(self.src(b'v1'), 'Map')
        stored = [Path(self.proj, 'builds', f).read_bytes() for f in self.builds()]
        self.assertIn(b'by hand', stored)
        self.assertEqual(self.deployed(), b'v1')

    def test_last_good_survives_cleanup_and_rollback(self):
        self.run_deploy(self.src(b'v1'), 'Map')
        self.run_deploy('--mark-good', 'Map')
        for v in (b'v2', b'v3', b'v4'):
            self.run_deploy(self.src(v), 'Map')
        self.assertEqual(len(self.builds()), 3)                  # keep 2 + the last good one
        self.run_deploy('--rollback', 'Map')
        self.assertEqual(self.deployed(), b'v1')


@unittest.skipUnless(os.name == 'nt', 'Windows only')
class EditorSession(unittest.TestCase):
    def ps(self, code, temp):
        env = dict(os.environ, TEMP=temp)
        r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', code],
                           cwd=os.path.join(ROOT, 'bridge'), env=env, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_other_caller_refused(self):
        temp = tempfile.mkdtemp()
        try:
            self.assertEqual(self.ps("./session.ps1 begin A -Map M", temp)[0], 0)
            _, out = self.ps(". ./lock.ps1; $env:RLUDK_SESSION='B'; try { Assert-BridgeSession; 'ALLOWED' } catch { 'REFUSED' }", temp)
            self.assertIn('REFUSED', out)
            _, out = self.ps(". ./lock.ps1; $env:RLUDK_SESSION='A'; Assert-BridgeSession; 'ALLOWED'", temp)
            self.assertIn('ALLOWED', out)
            self.ps("./session.ps1 end A", temp)
            _, out = self.ps(". ./lock.ps1; try { Assert-BridgeSession; 'ALLOWED' } catch { 'REFUSED' }", temp)
            self.assertIn('ALLOWED', out)
        finally:
            shutil.rmtree(temp)


if __name__ == '__main__':
    unittest.main()
