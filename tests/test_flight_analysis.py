import unittest
from aion.flight_analysis import inspect_flight_entry


class FlightEntryTests(unittest.TestCase):
    def test_rex_and_register_writes_are_candidates_without_owner_proof(self):
        # mov byte [r8+545],5; mov byte [rcx+545],al; ret
        code=bytes.fromhex('41c6802102000005888121020000c3')
        report=inspect_flight_entry(code,0x1000,0x10000)
        writes=report['movement_mode_write_candidates']
        self.assertEqual(len(writes),2)
        self.assertEqual(writes[0]['base_register'],'r8')
        self.assertTrue(writes[0]['candidate_mode_5'])
        self.assertIsNone(writes[1]['immediate'])
        self.assertFalse(report['flight_transition_verified'])
        self.assertFalse(writes[0]['component_owner_proven'])

    def test_read_wider_write_and_rip_relative_are_not_component_candidates(self):
        for code in ('0fb68121020000c3','c7812102000005000000c3','c6052102000005c3'):
            with self.subTest(code=code):
                self.assertEqual(inspect_flight_entry(bytes.fromhex(code),0x1000,0x10000)['movement_mode_write_candidates'],[])

    def test_ret_prevents_scanning_next_function_as_same_entry(self):
        result=inspect_flight_entry(bytes.fromhex('c3c6812102000005'),0x1000,0x10000)
        self.assertEqual(result['movement_mode_write_candidates'],[])
        self.assertFalse(result['full_control_flow_analyzed'])

    def test_call_is_recorded_without_executing_or_following_it(self):
        result=inspect_flight_entry(bytes.fromhex('e8fb0f0000c3'),0x1000,0x10000)
        self.assertEqual(result['direct_calls'][0]['target_rva'],0x2000)
        self.assertFalse(result['game_actions_executed'])
