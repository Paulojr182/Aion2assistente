import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'analysis_deps'))
from aion.input_consumer_diagnostic import axis_memory_references

class AxisConsumerDiagnosticTests(unittest.TestCase):
    def test_captured_handler_contains_forward_axis_store(self):
        path=Path(__file__).resolve().parent/'fixtures/forward_axis_handler.json'
        fixture=json.loads(path.read_text('utf-8'))
        hits=axis_memory_references(bytes.fromhex(fixture['code_hex']),fixture['rva'])
        self.assertTrue(any('movsd qword ptr [rax + 0x9a8], xmm0'==hit['instruction'] for hit in hits))
    def test_float_field_at_same_offset_is_not_double_axis(self):
        self.assertEqual(axis_memory_references(bytes.fromhex('f30f1080a8090000c3'),0x1000),[])
    def test_vector_read_covering_axis_is_preserved(self):
        hits=axis_memory_references(bytes.fromhex('0f1080a8090000c3'),0x1000)
        self.assertEqual(len(hits),1)
    def test_direct_calls_stop_at_return_and_tail_jump(self):
        from aion.input_consumer_diagnostic import direct_input_calls
        self.assertEqual(direct_input_calls(bytes.fromhex('e810000000c3e820000000'),0x1000),[0x1015])
        self.assertEqual(direct_input_calls(bytes.fromhex('e910000000e820000000'),0x1000),[0x1015])

    def test_double_axis_read_is_preserved(self):
        hits=axis_memory_references(bytes.fromhex('f20f1080a8090000c3'),0x1000)
        self.assertEqual(len(hits),1)
        self.assertEqual(hits[0]['rva'],0x1000)

if __name__=='__main__':unittest.main()
