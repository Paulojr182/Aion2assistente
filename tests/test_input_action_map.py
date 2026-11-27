import struct
import unittest
from aion.input_action_map import InputActionMapError, read_input_action_map,read_input_subscription_map,read_input_definition_map
from aion.input_action_map import control_key_hash,read_input_control_map
from aion.input_action_map import read_input_route_map


class InputActionMapTests(unittest.TestCase):
    def fixture(self):
        header = bytearray(80)
        struct.pack_into('<Qii', header, 0, 0x200000, 2, 2)
        struct.pack_into('<I', header, 16, 3)
        struct.pack_into('<iiii', header, 40, 2, 128, -1, 0)
        struct.pack_into('<Q', header, 64, 0x300000)
        struct.pack_into('<i', header, 72, 2)
        entries = bytearray(24)
        struct.pack_into('<BB2xii', entries, 0, 184, 7, 1, 0)
        struct.pack_into('<BB2xii', entries, 12, 186, 9, -1, 0)
        memory = {0x100000: header, 0x200000: entries,
                  0x300000: bytearray(struct.pack('<ii', 0, -1))}
        def read(address, size):
            return bytes(memory[address][:size])
        return memory, read

    def test_collision_chain_returns_raw_values(self):
        _, read = self.fixture()
        self.assertEqual(read_input_action_map(read, 0x100000), {184: 7, 186: 9})

    def test_cycle_rejected(self):
        memory, read = self.fixture()
        struct.pack_into('<i', memory[0x200000], 16, 0)
        with self.assertRaises(InputActionMapError):read_input_action_map(read, 0x100000)

    def test_duplicate_action_rejected(self):
        memory, read = self.fixture()
        memory[0x200000][12] = 184
        with self.assertRaises(InputActionMapError):read_input_action_map(read, 0x100000)

    def test_wrong_hash_rejected(self):
        memory, read = self.fixture()
        memory[0x200000][0] = 185
        with self.assertRaises(InputActionMapError):read_input_action_map(read, 0x100000)

    def test_unreachable_occupied_entry_rejected(self):
        memory, read = self.fixture()
        struct.pack_into('<i', memory[0x200000], 4, -1)
        with self.assertRaises(InputActionMapError):read_input_action_map(read, 0x100000)

    def test_concurrent_mutation_rejected(self):
        _, read = self.fixture()
        calls = {}
        def changing(address, size):
            calls[address] = calls.get(address, 0) + 1
            raw = read(address, size)
            if address == 0x200000 and calls[address] > 1:
                raw = raw[:1] + b'\x08' + raw[2:]
            return raw
        with self.assertRaises(InputActionMapError):read_input_action_map(changing, 0x100000)

    def test_empty_map_does_not_read_null_storage(self):
        header = bytearray(80)
        struct.pack_into('<i', header, 48, -1)
        def read(address, size):
            self.assertEqual(address, 0x100000)
            return bytes(header[:size])
        self.assertEqual(read_input_action_map(read, 0x100000), {})

    def test_inline_bits_cannot_overrun_header(self):
        memory, read = self.fixture()
        struct.pack_into('<i', memory[0x100000], 44, 256)
        with self.assertRaises(InputActionMapError):read_input_action_map(read, 0x100000)
    def subscription_fixture(self):
        memory,read=self.fixture()
        entries=bytearray(96)
        for index,key in enumerate((184,186)):
            entries[index*48]=key
            entries[index*48+8:index*48+40]=bytes([key])*32
            struct.pack_into('<ii',entries,index*48+40,1 if index==0 else -1,0)
        memory[0x200000]=entries
        return memory,read
    def test_subscription_records_preserve_full_value(self):
        _,read=self.subscription_fixture()
        self.assertEqual(read_input_subscription_map(read,0x100000),{184:bytes([184])*32,186:bytes([186])*32})
    def test_subscription_hash_is_checked_at_its_own_offset(self):
        memory,read=self.subscription_fixture()
        struct.pack_into('<i',memory[0x200000],44,1)
        with self.assertRaises(InputActionMapError):read_input_subscription_map(read,0x100000)
    def definition_fixture(self):
        memory,read=self.fixture();entries=bytearray(144)
        for index,key in enumerate((184,186)):
            entries[index*72]=key
            entries[index*72+8:index*72+64]=bytes([key])*56
            struct.pack_into('<ii',entries,index*72+64,1 if index==0 else -1,0)
        memory[0x200000]=entries
        return memory,read
    def test_definition_record_ends_before_hash_links(self):
        _,read=self.definition_fixture()
        self.assertEqual(read_input_definition_map(read,0x100000),{184:bytes([184])*56,186:bytes([186])*56})
    def test_definition_cycle_is_rejected(self):
        memory,read=self.definition_fixture();struct.pack_into('<i',memory[0x200000],136,0)
        with self.assertRaises(InputActionMapError):read_input_definition_map(read,0x100000)
    def test_control_hash_uses_both_key_bytes(self):
        self.assertEqual(control_key_hash((0,0)),0x9e3779b9)
        self.assertEqual(control_key_hash((1,0)),0x9e3779f8)
        self.assertNotEqual(control_key_hash((1,0)),control_key_hash((1,1)))
    def control_fixture(self):
        memory,read=self.fixture();entries=bytearray(64)
        for index,key in enumerate((1,3)):
            entries[index*32]=key
            entries[index*32+8:index*32+24]=bytes([key])*16
            struct.pack_into('<ii',entries,index*32+24,1 if index==0 else -1,0)
        memory[0x200000]=entries
        return memory,read
    def test_control_map_preserves_pair_keys(self):
        _,read=self.control_fixture()
        self.assertEqual(read_input_control_map(read,0x100000),{(1,0):bytes([1])*16,(3,0):bytes([3])*16})
    def test_second_key_byte_is_checked_against_bucket(self):
        memory,read=self.control_fixture();memory[0x200000][1]=1
        with self.assertRaises(InputActionMapError):read_input_control_map(read,0x100000)
    def test_route_map_uses_byte_hash_instead_of_pair_hash(self):
        memory,read=self.control_fixture()
        memory[0x200000][0]=184;memory[0x200000][32]=186
        self.assertEqual(read_input_route_map(read,0x100000),{184:bytes([1])*16,186:bytes([3])*16})
