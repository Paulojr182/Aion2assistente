import hashlib,json,os,subprocess,unittest
from pathlib import Path

@unittest.skipUnless(os.name=='nt','Teste do componente Windows compilado')
class NativeLeaseClockTests(unittest.TestCase):
    def test_compiled_watchdog_deadline_and_stop(self):
        base=Path(__file__).resolve().parents[1]
        manifest=json.loads((base/'native/probe_build.json').read_text('utf-8'))
        artifact=manifest['artifacts']['lease_clock_test']
        executable=base/'native'/artifact['filename']
        self.assertFalse(artifact['supports_controlled_game_calls'])
        self.assertEqual(hashlib.sha256(executable.read_bytes()).hexdigest(),artifact['sha256'])
        source=(base/'native/lease_clock_test.cpp').read_bytes()+(base/'native/lease_clock.h').read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(),artifact['source_sha256'])
        result=subprocess.run([str(executable)],capture_output=True,text=True,timeout=5,
                              creationflags=subprocess.CREATE_NO_WINDOW,check=True)
        report=json.loads(result.stdout)
        self.assertTrue(report['late_heartbeat_rejected'])
        self.assertTrue(report['stop_expires_lease'])
