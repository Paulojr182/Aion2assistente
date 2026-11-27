import ctypes as C
import unittest
import test_native_macro_cycle as macro_tests
from aion.native_flight_packet import (FlightTogglePacket,make_flight_toggle_packet,
    FlightMovementPacket,make_flight_movement_packet)
from aion.native_movement import make_movement_packet
from aion.native_macro_cycle import make_macro_cycle_packet
from aion.reflection_fields import ReflectionError


class FlightPacketTests(unittest.TestCase):
    def setUp(self):
        self.bindings=macro_tests.NativeMacroFrameTests().fixture()
        self.bindings['action_name']='Move_Fly'
        self.bindings['bindings']=self.bindings['bindings'][:1]
        self.bindings['bindings'][0].update(event=1,delegate_event=1,action_id=4)
        pawn=self.bindings['frame_objects']['pawn']
        self.profile={'session':'test:1','player_identity':[pawn['index'],pawn['serial']],
            'movement':{'class':'AionCharMovementComponent','address':0x90000,
                        'identity':[88,99],'MovementMode':1,'CustomMovementMode':0}}

    def packet(self,**kwargs):return make_flight_toggle_packet(self.bindings,self.profile,session='test:1',**kwargs)

    def test_abi_and_default_never_executes(self):
        packet=self.packet()
        self.assertEqual(C.sizeof(FlightTogglePacket),856)
        self.assertEqual(FlightTogglePacket.movement_component.offset,832)
        self.assertEqual(packet.execute,0)
        self.assertEqual(packet.mode,9)

    def test_explicit_execution_preserves_single_binding(self):
        packet=self.packet(execute=True)
        self.assertEqual(packet.execute,1)
        self.assertEqual(packet.start_delegate,packet.stop_delegate)

    def test_flying_custom_mode_or_other_player_rejected(self):
        for mode in (0,2,3,5,6):
            self.profile['movement']['MovementMode']=mode
            with self.subTest(mode=mode),self.assertRaises(ReflectionError):self.packet()
        self.profile['movement']['MovementMode']=1
        self.profile['player_identity']=[88,99]
        with self.assertRaises(ReflectionError):self.packet()

    def test_unverified_binding_wrong_id_and_wrong_trigger_rejected(self):
        for changes in ({'native_code_validated':False},{'action_id':66},{'event':2,'delegate_event':2}):
            original=dict(self.bindings['bindings'][0])
            self.bindings['bindings'][0].update(changes)
            with self.subTest(changes=changes),self.assertRaises(ReflectionError):self.packet()
            self.bindings['bindings'][0]=original

    def test_flight_cannot_be_sent_as_macro(self):
        with self.assertRaises(ReflectionError):make_macro_cycle_packet(self.bindings,session='test:1')


class FlightMovementPacketTests(unittest.TestCase):
    def setUp(self):
        self.bindings=macro_tests.NativeMacroFrameTests().fixture()
        self.bindings['action_name']='Action';self.bindings['bindings']=self.bindings['bindings'][:1]
        self.bindings['bindings'][0].update(event=1,delegate_event=1,action_id=66)
        self.movement_profile={'session':'test:1','function':{'address':0x80000,'index':10,'serial':0},
            'owner_class':{'address':0x90000,'index':11,'serial':0},'thunk_rva':3000,'movement_rva':4000}
        self.state={'session':'test:1','player_identity':[1,11],
            'movement':{'class':'AionCharMovementComponent','address':0xa0000,'identity':[12,14],
                        'MovementMode':5,'CustomMovementMode':0}}

    def packet(self,**kwargs):
        return make_flight_movement_packet(self.bindings,self.movement_profile,self.state,session='test:1',**kwargs)

    def test_3d_packet_abi_and_explicit_vertical_pulse(self):
        packet=self.packet(direction=(0,0,1),execute=True,duration_ms=100)
        self.assertEqual(C.sizeof(FlightMovementPacket),928)
        self.assertEqual(FlightMovementPacket.movement_component.offset,912)
        self.assertEqual(tuple(packet.direction),(0,0,1))
        self.assertEqual(packet.duration_ms,100)

    def test_stream_uses_same_abi_and_short_renewable_lease(self):
        packet=self.packet(direction=(0,0,1),execute=True,duration_ms=700,stream=True)
        self.assertEqual(C.sizeof(packet),928)
        self.assertEqual(packet.execute,2)
        self.assertEqual(packet.duration_ms,700)

    def test_stream_release_can_stop_after_losing_flight(self):
        self.state['movement']['MovementMode']=3
        packet=self.packet(direction=(0,0,0),execute=True,duration_ms=700,stream=True,stream_stop=True)
        self.assertEqual(packet.execute,3)
        with self.assertRaises(ReflectionError):
            self.packet(direction=(0,0,1),execute=True,stream=True)

    def test_stream_stop_requires_stream_mode(self):
        with self.assertRaises(ReflectionError):
            self.packet(direction=(0,0,0),execute=True,stream_stop=True)

    def test_ground_packet_still_rejects_vertical_direction(self):
        with self.assertRaises(ReflectionError):
            make_movement_packet(self.bindings,self.movement_profile,session='test:1',direction=(0,0,1),execute=True)

    def test_ground_or_unobserved_flight_cannot_create_3d_packet(self):
        for value in (1,3,6,True,None):
            self.state['movement']['MovementMode']=value
            with self.subTest(mode=value),self.assertRaises(ReflectionError):self.packet(direction=(0,0,1))

    def test_invalid_direction_and_unbounded_duration_rejected(self):
        for direction in ((0,0,2),(0,0,float('nan')),(0,True,0),(0,0,0)):
            with self.subTest(direction=direction),self.assertRaises(ReflectionError):
                self.packet(direction=direction,execute=True)
        for duration in (0,1501,True):
            with self.subTest(duration=duration),self.assertRaises(ReflectionError):
                self.packet(direction=(0,0,1),duration_ms=duration)
