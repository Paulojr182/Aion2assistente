from dataclasses import replace
import hashlib,tempfile,threading,time,unittest
from pathlib import Path
import test_native_macro_cycle as frames
from aion.macro_loop import MacroSnapshot,MacroTarget,TargetChanged
from aion.macro_transport import MacroTransport


class Reader:
    session='test:1'
    def __init__(self,base):self.base=Path(base);self.playing=False
    def load(self,name):
        return {'artifacts':{'macro_cycle':{'filename':'owned-test.dll','sha256':hashlib.sha256(b'not-loaded').hexdigest()}}}
    def bindings(self,action='Macro'):
        fixture=frames.NativeMacroFrameTests('test_native_packet_abi').fixture()
        if action!='Macro':
            fixture['action_name']=action;fixture['bindings']=fixture['bindings'][:1]
            fixture['bindings'][0].update(event=1,delegate_event=1,action_id=67)
        return fixture
    def snapshot(self):
        return MacroSnapshot('owned',time.monotonic(),100,100,self.playing,MacroTarget((9,10),100,100,True),
                             player_identity=(1,11),input_identity=(4,14))
    def require_target(self,snapshot):return self.snapshot()


class OwnedTransport(MacroTransport):
    def __init__(self,reader):
        super().__init__(reader);self.starts=0;self.history=[];self.release=None
    def _run(self,packet,*,persistent=False):
        if packet.mode==4:
            self.release=threading.Event();self.reader.playing=True;self.starts+=1;self.history.append('begin')
            self.posted.set();self.release.wait(2);self.reader.playing=False
            return {'probe_result':0,'macro_state_trace':[False,True,False]}
        if packet.mode==5:
            self.history.append('renew')
            return {'probe_result':0 if self.reader.playing else 32,'macro_lease_renewed':self.reader.playing}
        if packet.mode in (6,7):
            self.history.append('stop');self.reader.playing=False
            if self.release is not None:self.release.set()
            return {'probe_result':0,'macro_stop_confirmed':True}
        if packet.mode==3:
            if self.reader.playing:raise AssertionError('Selection must follow confirmed stop')
            self.history.append('next');return {'probe_result':0,'next_target_dispatched':True}
        raise AssertionError('Unexpected owned-test mode')


class MacroTransportTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();base=Path(self.directory.name)
        (base/'native').mkdir();(base/'native/owned-test.dll').write_bytes(b'not-loaded')
        self.transport=OwnedTransport(Reader(base))
    def tearDown(self):
        self.transport.close();self.directory.cleanup()
    def test_heartbeats_keep_one_macro_start_for_same_enemy(self):
        self.assertTrue(self.transport.ensure_macro(self.transport.snapshot()))
        self.assertTrue(self.transport.ensure_macro(self.transport.snapshot()))
        self.assertEqual(self.transport.starts,1)
        self.assertGreaterEqual(self.transport.history.count('renew'),2)
        self.transport.stop_macro(force=True)
        self.assertFalse(self.transport.reader.playing)
    def test_next_enemy_command_waits_for_macro_release(self):
        self.transport.ensure_macro(self.transport.snapshot())
        snapshot=self.transport.snapshot()
        self.transport.reader.snapshot=lambda:replace(snapshot,target=None)
        self.transport.next_target(snapshot)
        self.assertLess(self.transport.history.index('stop'),self.transport.history.index('next'))
        self.assertFalse(self.transport.reader.playing)
    def test_next_target_is_skipped_when_fresh_read_has_live_enemy(self):
        snapshot=replace(self.transport.snapshot(),target=None)
        with self.assertRaises(TargetChanged):
            self.transport.next_target(snapshot)
        self.assertNotIn('next',self.transport.history)

    def test_native_duration_end_restarts_macro_on_living_target(self):
        self.transport.ensure_macro(self.transport.snapshot());self.transport.reader.playing=False
        self.assertTrue(self.transport.ensure_macro(self.transport.snapshot()))
        self.assertEqual(self.transport.starts,2)
    def test_closing_idle_panel_does_not_stop_unowned_manual_macro(self):
        self.transport.reader.playing=True;self.transport.snapshot()
        self.transport.close()
        self.assertTrue(self.transport.reader.playing)
        self.assertNotIn('stop',self.transport.history)
    def test_connection_preflight_does_not_send_a_native_message(self):
        self.assertTrue(self.transport.validate(use_hook=False))
        self.assertEqual(self.transport.history,[])
