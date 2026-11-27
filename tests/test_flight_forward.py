import ctypes as C
import unittest
from unittest.mock import patch
import test_native_macro_cycle as frames
from aion.native_flight_forward import FlightForwardPacket,make_flight_forward_packet
from aion.reflection_fields import ReflectionError
from aion.background_probe import probe_thread

class ForwardFlightTests(unittest.TestCase):
    def setUp(self):
        self.bindings=frames.NativeMacroFrameTests().fixture()
        self.bindings['action_name']='Move_Forward'
        for event,item in zip((1,16),self.bindings['bindings']):
            item.update(event=event,delegate_event=event,action_id=1)
        self.state={'session':'test:1','player_identity':[1,11],
            'movement':{'class':'AionCharMovementComponent','address':0xa0000,'identity':[12,14],
                        'MovementMode':5,'CustomMovementMode':0}}
    def packet(self,**kwargs):
        return make_flight_forward_packet(self.bindings,self.state,session='test:1',**kwargs)
    def test_rejected_live_test_stops_before_process_access(self):
        import probe_flight_forward as diagnostic
        with patch.object(diagnostic,'find_pid',side_effect=AssertionError('live process accessed')), patch('builtins.print'):
            diagnostic.main()

    def test_default_validates_without_moving(self):
        p=self.packet()
        self.assertEqual(C.sizeof(p),864)
        self.assertEqual((p.mode,p.execute,p.hold_ms),(10,0,1000))
        self.assertNotEqual(p.start_delegate,p.stop_delegate)
    def test_hold_is_explicit_and_bounded(self):
        self.assertEqual(self.packet(execute=True).execute,1)
        for duration in (0,49,1501,True):
            with self.subTest(duration=duration),self.assertRaises(ReflectionError):self.packet(hold_ms=duration)
    def test_only_current_flying_character_is_accepted(self):
        for mode in (1,3,6,True):
            self.state['movement']['MovementMode']=mode
            with self.subTest(mode=mode),self.assertRaises(ReflectionError):self.packet()
    def test_only_real_forward_binding_is_accepted(self):
        self.bindings['action_name']='Move_Right'
        with self.assertRaises(ReflectionError):self.packet()
    def test_delivery_accepts_validates_and_executes_only_this_protocol(self):
        for execute in (False,True):
            p=self.packet(execute=execute)
            with patch('aion.background_probe.Path.resolve',side_effect=RuntimeError('artifact validation')),self.assertRaisesRegex(RuntimeError,'artifact validation'):
                probe_thread(None,None,'unused.dll','unused',packet=p,protocol='flight_forward')
        p=self.packet();p.hold_ms=1501
        with self.assertRaises(ValueError):probe_thread(None,None,'unused.dll','unused',packet=p,protocol='flight_forward')

if __name__=='__main__':unittest.main()
