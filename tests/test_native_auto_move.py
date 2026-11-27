import ctypes as C
import json
import unittest
from unittest.mock import patch
from aion.native_macro_cycle import MacroCyclePacket
from pathlib import Path
from aion.native_auto_move import AutoMovePacket, make_auto_move_packet
from aion.reflection_fields import ReflectionError

BASE = Path(__file__).resolve().parents[1]


class AutoMovePacketTests(unittest.TestCase):
    def test_abi_matches_native_static_assert(self):
        self.assertEqual(C.sizeof(AutoMovePacket), 2440)

    def test_invalid_goal_rejected_before_frame(self):
        for goal in ((0, 0), (float('nan'), 0, 0), (1e9, 0, 0), ('1', 0, 0)):
            with self.subTest(goal=goal), self.assertRaises(ReflectionError):
                make_auto_move_packet({}, session='s', goal=goal)

    def test_map_position_is_opt_in_and_preserves_packet_abi(self):
        with patch('aion.native_auto_move.make_collect_packet', return_value=MacroCyclePacket()):
            legacy = make_auto_move_packet({}, session='s', goal=(1, 2, 3))
            positional = make_auto_move_packet({}, session='s', goal=(1, 2, 3), map_position=True)
        self.assertEqual(legacy.map_mode, 0)
        self.assertEqual(positional.map_mode, 2)
        self.assertEqual(list(positional.goal), [1, 2, 3])
        self.assertEqual(positional.execute, 0)

    def test_aerial_packet_requires_positional_mode(self):
        with self.assertRaises(ReflectionError):
            make_auto_move_packet({}, session='s', goal=(1, 2, 3), map_flight=True)
        with patch('aion.native_auto_move.make_collect_packet', return_value=MacroCyclePacket()):
            packet = make_auto_move_packet({}, session='s', goal=(1, 2, 3), map_position=True, map_flight=True)
        self.assertEqual(packet.map_mode, 4)

    def test_manager_requires_aerial_positional_request(self):
        for options in ({}, {'map_position': True}):
            with self.subTest(options=options), self.assertRaises(ReflectionError):
                make_auto_move_packet({}, session='s', goal=(1, 2, 3), map_manager=True, **options)
        with patch('aion.native_auto_move.make_collect_packet', return_value=MacroCyclePacket()):
            packet = make_auto_move_packet({}, session='s', goal=(1, 2, 3), map_position=True, map_flight=True, map_manager=True)
        self.assertEqual(packet.map_mode, 5)
        self.assertEqual(C.sizeof(packet), 2440)

    def test_map_stop_is_isolated(self):
        with patch('aion.native_auto_move.make_collect_packet', return_value=MacroCyclePacket()):
            packet = make_auto_move_packet({}, session='s', goal=(0, 0, 0), map_stop=True)
        self.assertEqual(packet.map_mode, 3)
        for options in ({'map_position': True}, {'plan': True}, {'map_mode': True}, {'flag_only': True}):
            with self.subTest(options=options), self.assertRaises(ReflectionError):
                make_auto_move_packet({}, session='s', goal=(0, 0, 0), map_stop=True, **options)

    def test_map_position_rejects_legacy_flags_and_planning(self):
        for options in ({'plan': True}, {'map_mode': True}, {'flag': (0x164, 2, 1)}, {'flag_only': True}):
            with self.subTest(options=options), self.assertRaises(ReflectionError):
                make_auto_move_packet({}, session='s', goal=(1, 2, 3), map_position=True, **options)

    def test_artifact_registered_and_fingerprint_generated(self):
        artifact = json.loads((BASE / 'native/probe_build.json').read_text('utf-8'))['artifacts']['auto_move']
        self.assertTrue(artifact['supports_controlled_game_calls'])
        header = (BASE / 'native/auto_move_fingerprints.h').read_text('utf-8')
        self.assertIn('move_to_location_rva = 154065728', header)


if __name__ == '__main__':
    unittest.main()
