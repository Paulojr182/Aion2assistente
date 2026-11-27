import ctypes as C,unittest
from aion.background_probe import ProbePacket,MAGIC


class BackgroundProbeABITests(unittest.TestCase):
    def test_packet_matches_native_size_and_offsets(self):
        self.assertEqual(C.sizeof(ProbePacket),104)
        self.assertEqual(ProbePacket.state.offset,16)
        self.assertEqual(ProbePacket.nonce.offset,32)
        self.assertEqual(ProbePacket.observed_pid.offset,96)
    def test_pid_and_thread_do_not_truncate_64bit_identity_fields(self):
        packet=ProbePacket();packet.magic=MAGIC;packet.expected_base=0x140000000;packet.expected_birth=134383009050821280
        restored=ProbePacket.from_buffer_copy(bytes(packet))
        self.assertEqual(restored.expected_base,0x140000000);self.assertEqual(restored.expected_birth,packet.expected_birth)


class FlightStreamDeliveryTests(unittest.TestCase):
    def test_stream_commands_pass_delivery_validation_without_touching_game(self):
        from unittest.mock import patch
        from aion.background_probe import probe_thread
        from aion.native_flight_packet import FlightMovementPacket
        for execute in (0,1,2,3):
            packet=FlightMovementPacket();packet.mode=8;packet.execute=execute
            with self.subTest(execute=execute), patch('aion.background_probe.Path.resolve',side_effect=RuntimeError('reached artifact validation')), self.assertRaisesRegex(RuntimeError,'reached artifact validation'):
                probe_thread(None,None,'not-loaded.dll','unused',packet=packet,protocol='flight_movement')

    def test_unknown_stream_command_is_rejected_before_delivery(self):
        from aion.background_probe import probe_thread
        from aion.native_flight_packet import FlightMovementPacket
        packet=FlightMovementPacket();packet.mode=8;packet.execute=4
        with self.assertRaises(ValueError):
            probe_thread(None,None,'not-loaded.dll','unused',packet=packet,protocol='flight_movement')

    def test_stream_commands_do_not_expand_other_protocols(self):
        from aion.background_probe import probe_thread
        from aion.native_flight_packet import FlightTogglePacket
        packet=FlightTogglePacket();packet.mode=9;packet.execute=3   # 2 agora = pousar (V)
        with self.assertRaises(ValueError):
            probe_thread(None,None,'not-loaded.dll','unused',packet=packet,protocol='flight')
