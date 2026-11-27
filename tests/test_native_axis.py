import ctypes as C
import json
import unittest
from pathlib import Path
import test_native_macro_cycle as macro_tests
from aion.native_axis_packet import AxisPacket, make_axis_packet
from aion.background_probe import probe_thread
from aion.reflection_fields import ReflectionError

BASE = Path(__file__).resolve().parent.parent


class AxisPacketTests(unittest.TestCase):
    def setUp(self):
        self.bindings = macro_tests.NativeMacroFrameTests().fixture()
        self.bindings['action_name'] = 'Move_Forward'
        self.bindings['bindings'][0].update(event=1, delegate_event=1, action_id=1)
        self.bindings['bindings'][1].update(event=16, delegate_event=16, action_id=1)

    def packet(self, **kwargs):
        kwargs.setdefault('axis', 'Move_Forward')
        kwargs.setdefault('value', 1.0)
        return make_axis_packet(self.bindings, session='test:1', **kwargs)

    def test_abi_and_default_never_executes(self):
        packet = self.packet()
        self.assertEqual(C.sizeof(AxisPacket), 848)
        self.assertEqual(AxisPacket.value.offset, 832)
        self.assertEqual((packet.execute, packet.mode, packet.value, packet.stop), (0, 10, 1.0, 0))
        self.assertNotEqual(packet.start_delegate, packet.stop_delegate)
        self.assertEqual(self.packet(value=0.0, stop=True, execute=True).stop, 1)
        with self.assertRaises(ReflectionError):
            self.packet(value=0.5, stop=True)

    def test_right_axis_uses_its_own_mode_and_id(self):
        self.bindings['action_name'] = 'Move_Right'
        for item in self.bindings['bindings']:
            item['action_id'] = 2
        packet = self.packet(axis='Move_Right', value=-0.5, execute=True)
        self.assertEqual((packet.mode, packet.execute, packet.value), (11, 1, -0.5))

    def test_wrong_axis_id_action_or_validation_rejected(self):
        for changes in ({'native_code_validated': False}, {'action_id': 2}, {'event': 2, 'delegate_event': 2}, {'event': 4, 'delegate_event': 4}):
            bindings = json.loads(json.dumps(self.bindings))
            bindings['bindings'][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ReflectionError):
                make_axis_packet(bindings, session='test:1', axis='Move_Forward', value=1.0)
        with self.assertRaises(ReflectionError):
            self.packet(axis='Move_Right')
        with self.assertRaises(ReflectionError):
            self.packet(axis='Move_Fly')

    def test_invalid_values_and_session_rejected(self):
        for value in (float('nan'), float('inf'), 1.5, -1.01, '1', None):
            with self.subTest(value=value), self.assertRaises(ReflectionError):
                self.packet(value=value)
        with self.assertRaises(ReflectionError):
            self.packet(execute=1)
        with self.assertRaises(ReflectionError):
            make_axis_packet(self.bindings, session='other:2', axis='Move_Forward', value=1.0)

    def test_probe_rejects_malformed_axis_packets_before_any_native_call(self):
        packet = self.packet()
        packet.mode = 9
        with self.assertRaises(ValueError):
            probe_thread(None, None, 'x', 'y', packet=packet, protocol='axis')
        packet = self.packet()
        packet.stop = 2
        with self.assertRaises(ValueError):
            probe_thread(None, None, 'x', 'y', packet=packet, protocol='axis')


class AxisNativeSourceTests(unittest.TestCase):
    def test_native_source_pins_layout_and_safety_properties(self):
        source = (BASE / 'native/axis_pulse.cpp').read_text('utf-8')
        self.assertIn('sizeof(AxisPacket)==848', source)
        self.assertIn('p.value<-1.0 || p.value>1.0', source)
        for forbidden in ('SendInput', 'PostMessage', 'keybd_event', 'SetMovementMode', 'ClientCheatFly', 'WriteProcessMemory'):
            self.assertNotIn(forbidden, source)
        header = (BASE / 'native/internal_action_fingerprints.h').read_text('utf-8')
        for name in ('axis_method_bytes', 'axis_method_mask', 'axis_delegate_bytes', 'axis_delegate_rel'):
            self.assertIn(name, header)

    def test_axis_templates_are_complete_and_match_captured_registry_roots(self):
        records = {item['name']: item for item in json.loads((BASE / 'internal_action_templates.json').read_text('utf-8'))}
        self.assertEqual(len(bytes.fromhex(records['axis_method']['expected'])), 1216)
        self.assertEqual(len(bytes.fromhex(records['axis_delegate']['expected'])), 136)
        self.assertEqual(records['axis_delegate']['registry_references'], [[28, 32], [50, 54]])

    def test_build_manifest_includes_axis_component(self):
        artifacts = json.loads((BASE / 'native/probe_build.json').read_text('utf-8'))['artifacts']
        self.assertTrue(artifacts['axis_pulse']['supports_controlled_game_calls'])
        self.assertTrue((BASE / 'native' / artifacts['axis_pulse']['filename']).is_file())


if __name__ == '__main__':
    unittest.main()
