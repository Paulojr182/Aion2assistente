import ast
import contextlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
import probe_flight_input_controls as diagnostic
from analyze_macro_dispatch import observe_input_maps

class FlightInputControlsTests(unittest.TestCase):
    def test_axis_lookup_comes_from_captured_axis_handler(self):
        from analyze_macro_dispatch import axis_control_lookup_from_code
        base=Path(__file__).resolve().parents[1]
        region=json.loads((base/'native_analysis/axis_code2.json').read_text('utf-8'))['regions']['axis_method']
        code=bytes.fromhex(region['bytes'])[:768]
        self.assertEqual(axis_control_lookup_from_code(code,region['rva'],0x20000000),0x8f153b0)
        with self.assertRaises(ValueError):axis_control_lookup_from_code(bytes(768),region['rva'],0x20000000)
        with self.assertRaises(ValueError):axis_control_lookup_from_code(code,region['rva'],100)

    def test_unrecognized_callback_is_not_promoted(self):
        from analyze_macro_dispatch import weak_control_callback_matches,capstone
        decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64)
        decoder.detail=True
        decoded=list(decoder.disasm(bytes.fromhex('488b4120ffd0c3'),0x1000))
        self.assertFalse(weak_control_callback_matches(decoded,0x9000))
        self.assertFalse(weak_control_callback_matches([],0x9000))

    def test_captured_axis_adapter_requires_exact_registry_and_opt_in(self):
        from analyze_macro_dispatch import weak_control_callback_matches,capstone
        base=Path(__file__).resolve().parents[1]
        callback=json.loads((base/'tests/fixtures/axis_control_adapter.json').read_text('utf-8'))
        decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);decoder.detail=True
        decoded=list(decoder.disasm(bytes.fromhex(callback['code_hex']),callback['rva']))
        decoded=decoded[:next(i for i,ins in enumerate(decoded) if ins.mnemonic=='ret')+1]
        references={ins.address+ins.size+op.mem.disp for ins in decoded for op in ins.operands
                    if op.type==capstone.CS_OP_MEM and op.mem.base==capstone.x86.X86_REG_RIP}
        registry=min(references)-16
        self.assertFalse(weak_control_callback_matches(decoded,registry))
        self.assertTrue(weak_control_callback_matches(decoded,registry,allow_axis_adapter=True))
        self.assertFalse(weak_control_callback_matches(decoded,registry+8,allow_axis_adapter=True))

    def test_invalid_action_rejected_before_process_read(self):
        process=Mock()
        for action in (0,3,True,255):
            with self.subTest(action=action),self.assertRaises(ValueError):
                observe_input_maps(process,controls=True,control_action_id=action)
        process.read.assert_not_called()

    def test_records_both_axes_without_executing_handlers(self):
        reader=Mock(session='current',roots={'name_pool_rva':100})
        reader.process.side_effect=lambda budget:contextlib.nullcontext(object())
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(diagnostic,'BASE',Path(directory)),patch.object(diagnostic,'find_pid',return_value=10),patch.object(diagnostic,'MacroReader',return_value=reader),patch.object(diagnostic,'observe_input_maps',return_value={'game_functions_called':False}) as inspect,patch('aion.input_consumer_diagnostic.capture_controller_axis_consumers',return_value={'scanned':2,'candidates':[]}),patch('builtins.print'):
                diagnostic.main()
            result=json.loads((Path(directory)/'native_analysis/flight_input_controls.json').read_text('utf-8'))
        self.assertEqual([c.kwargs['control_action_id'] for c in inspect.call_args_list],[1,2])
        self.assertEqual(set(result['actions']),{'Move_Forward','Move_Right'})
        self.assertFalse(result['dispatch_approved'])
        for call in inspect.call_args_list:
            self.assertEqual(call.kwargs['validated_roots'],reader.roots)
            self.assertEqual(call.kwargs['expected_session'],'current')
        self.assertEqual([c.args[0] for c in reader.process.call_args_list],[67108864,67108864,16777216])

    def test_reused_roots_reject_changed_session_before_reads(self):
        process=Mock(session='new')
        with self.assertRaisesRegex(ValueError,'outra sessao'):
            observe_input_maps(process,controls=True,control_action_id=1,
                validated_roots={'name_pool_rva':100},expected_session='old')
        process.read.assert_not_called()

    def test_reused_roots_are_revalidated_without_recovery(self):
        process=Mock(session='same')
        roots={'name_pool_rva':100}
        with patch('aion.native_metadata.recover_observation',side_effect=AssertionError('recovery repeated')),patch('aion.name_pool.inspect_metadata',side_effect=ValueError('metadata validation reached')) as validate:
            with self.assertRaisesRegex(ValueError,'metadata validation reached'):
                observe_input_maps(process,controls=True,control_action_id=1,
                    validated_roots=roots,expected_session='same')
        validate.assert_called_once_with(process,roots)

    def test_saves_access_denied_without_sending_movement(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(diagnostic,'BASE',Path(directory)),patch.object(diagnostic,'find_pid',return_value=10),patch.object(diagnostic,'MacroReader',side_effect=OSError(5,'Access denied')),patch('builtins.print'):
                diagnostic.main()
            result=json.loads((Path(directory)/'native_analysis/flight_input_controls.json').read_text('utf-8'))
        self.assertIn('Access denied',result['error'])
        self.assertEqual(result['actions'],{})
        self.assertFalse(result['game_functions_called'])

    def test_capture_contains_no_action_dispatch_calls(self):
        tree=ast.parse(Path(diagnostic.__file__).read_text('utf-8'))
        calls={getattr(n.func,'attr',getattr(n.func,'id','')) for n in ast.walk(tree) if isinstance(n,ast.Call)}
        self.assertFalse(calls & {'MacroTransport','probe_thread','auto_move','flight_takeoff','SendInput','write'})

if __name__=='__main__':unittest.main()
