import ctypes as C,unittest
from copy import deepcopy
from aion.native_macro_cycle import MacroCyclePacket,make_macro_cycle_packet,make_next_target_packet
from aion.native_macro_cycle import make_macro_lease_packet
from aion.native_macro_cycle import make_macro_lease_control_packet
from aion.reflection_fields import ReflectionError


class NativeMacroFrameTests(unittest.TestCase):
    def fixture(self):
        objects={name:{'address':0x10000+index*0x1000,'index':index,'serial':10+index,'class_size':1048}
                 for index,name in enumerate(('pawn','controller','component','input_target','action'),1)}
        binding={'binding_address':0x30000,'shared_address':0x40000,'delegate_address':0x50000,
            'event':2,'action_id':184,'delegate_event':2,'method_rva':1000,'callback_rva':2000,
            'target_index':4,'target_serial':14,'native_code_validated':True}
        second={**binding,'event':16,'delegate_event':16,'binding_address':0x31000,'shared_address':0x41000,'delegate_address':0x51000}
        return {'player_present':True,'frame_scope':{'session':'test:1','roots':{
            'name_pool_rva':100,'registry_rva':200,'global_weak_rva':300},'pawn_controller_offset':600,
            'controller_input_offset':700,'controller_component_offset':800},'frame_objects':objects,'bindings':[binding,second]}
    def test_native_packet_abi(self):
        self.assertEqual(C.sizeof(MacroCyclePacket),832)
        self.assertEqual(MacroCyclePacket.pool_rva.offset,104)
        self.assertEqual(MacroCyclePacket.differences.offset,304)
        self.assertEqual(MacroCyclePacket.macro_state_mask.offset,816)
    def test_default_mode_validates_without_execution(self):
        packet=make_macro_cycle_packet(self.fixture(),session='test:1')
        self.assertEqual(packet.mode,0);self.assertEqual(packet.input.index,4)
    def test_other_action_cannot_be_sent_as_macro(self):
        data=self.fixture();data['action_name']='Combat_NextTarget'
        with self.assertRaises(ReflectionError):make_macro_cycle_packet(data,session='test:1')
    def test_execution_requires_explicit_mode(self):
        self.assertEqual(make_macro_cycle_packet(self.fixture(),session='test:1',execute=True).mode,1)
    def test_unreviewed_binding_rejected(self):
        data=self.fixture();data['bindings'][0]['native_code_validated']=False
        with self.assertRaises(ReflectionError):make_macro_cycle_packet(data,session='test:1')
    def test_wrong_session_rejected(self):
        with self.assertRaises(ReflectionError):make_macro_cycle_packet(self.fixture(),session='test:2')
    def test_distinct_targets_rejected(self):
        data=deepcopy(self.fixture());data['bindings'][1]['target_serial']+=1
        with self.assertRaises(ReflectionError):make_macro_cycle_packet(data,session='test:1')
    def test_object_addresses_and_serials_do_not_wrap(self):
        for field,value in (('address',-1),('address',1<<64),('address',True),
                            ('serial',-1),('serial',1<<32),('serial',True)):
            with self.subTest(field=field,value=value):
                data=self.fixture();data['frame_objects']['pawn'][field]=value
                with self.assertRaises(ReflectionError):make_macro_cycle_packet(data,session='test:1')
    def test_capture_size_checked_before_ctypes_conversion(self):
        for value in ((1<<32)+1048,True,1048.0):
            with self.subTest(value=value):
                data=self.fixture();data['frame_objects']['input_target']['class_size']=value
                with self.assertRaises(ReflectionError):make_macro_cycle_packet(data,session='test:1')
    def test_root_offsets_and_delegate_pointers_do_not_wrap(self):
        mutations=(lambda d:d['frame_scope']['roots'].update(name_pool_rva=1<<64),
                   lambda d:d['frame_scope'].update(controller_input_offset=(1<<32)+700),
                   lambda d:d['bindings'][0].update(delegate_address=-1))
        for mutate in mutations:
            data=self.fixture();mutate(data)
            with self.assertRaises(ReflectionError):make_macro_cycle_packet(data,session='test:1')
    def target_fixture(self):
        data=self.fixture();data['action_name']='Combat_NextTarget'
        data['bindings']=data['bindings'][:1]
        data['bindings'][0].update(event=1,delegate_event=1,action_id=67)
        return data
    def test_next_target_defaults_to_validation(self):
        packet=make_next_target_packet(self.target_fixture(),session='test:1')
        self.assertEqual(packet.mode,2)
        self.assertEqual(packet.start_delegate,packet.stop_delegate)
    def test_next_target_execution_explicit(self):
        self.assertEqual(make_next_target_packet(self.target_fixture(),session='test:1',execute=True).mode,3)
    def test_macro_cannot_be_used_for_next_target(self):
        with self.assertRaises(ReflectionError):make_next_target_packet(self.fixture(),session='test:1',execute=True)
    def test_wrong_target_action_id_rejected(self):
        data=self.target_fixture();data['bindings'][0]['action_id']=184
        with self.assertRaises(ReflectionError):make_next_target_packet(data,session='test:1',execute=True)
    def test_macro_lease_requires_explicit_execution(self):
        self.assertEqual(make_macro_lease_packet(self.fixture(),session='test:1').mode,0)
        self.assertEqual(make_macro_lease_packet(self.fixture(),session='test:1',execute=True).mode,4)
    def test_lease_does_not_accept_target_binding(self):
        with self.assertRaises(ReflectionError):make_macro_lease_packet(self.target_fixture(),session='test:1',execute=True)
    def test_lease_control_has_closed_operations(self):
        self.assertEqual(make_macro_lease_control_packet(self.fixture(),session='test:1',operation='renew').mode,5)
        self.assertEqual(make_macro_lease_control_packet(self.fixture(),session='test:1',operation='stop').mode,6)
        with self.assertRaises(ReflectionError):make_macro_lease_control_packet(self.fixture(),session='test:1',operation='start_other_action')
    def test_renewal_cannot_use_another_action(self):
        with self.assertRaises(ReflectionError):make_macro_lease_control_packet(self.target_fixture(),session='test:1',operation='renew')
