import unittest
from aion.macro_probe import MacroSnapshot,compare_macro_snapshots
from aion.reflection_fields import ReflectionError


class MacroComparisonTests(unittest.TestCase):
    def snapshot(self,data,*,session='game:1',identity=(0x10000,1,7)):
        return MacroSnapshot(session,(0x20000,2,8),100,{'AutoBattleSystem':{
            'identity':identity,'class_name':'AutoBattleSystem','data':data}})
    def test_difference_does_not_claim_macro_state(self):
        result=compare_macro_snapshots(self.snapshot(b'\0\0'),self.snapshot(b'\0\1'))
        self.assertFalse(result['macro_state_validated'])
        self.assertEqual(result['roles']['AutoBattleSystem']['changes'],[{'offset':1,'before':0,'after':1,'single_bit_difference':True}])
    def test_session_change_rejected(self):
        with self.assertRaises(ReflectionError):compare_macro_snapshots(self.snapshot(b'0'),self.snapshot(b'1',session='game:2'))
    def test_recycled_object_rejected(self):
        with self.assertRaises(ReflectionError):compare_macro_snapshots(self.snapshot(b'0'),self.snapshot(b'1',identity=(0x10000,1,9)))
    def test_unbounded_difference_output_truncated(self):
        result=compare_macro_snapshots(self.snapshot(bytes(100)),self.snapshot(bytes([1])*100))['roles']['AutoBattleSystem']
        self.assertTrue(result['report_truncated']);self.assertEqual(result['changed_bytes'],100);self.assertEqual(len(result['changes']),64)
