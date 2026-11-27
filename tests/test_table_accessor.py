import json
from pathlib import Path
import struct
import unittest
from aion.table_accessor import decode_table_accessor
from aion.native_u32_table import TableReadError


class TableAccessorTests(unittest.TestCase):
    def code(self, *, clobber=b'', second=False):
        code=bytearray()
        def relative(opcode, target):
            code.extend(opcode+struct.pack('<i',target-(0x10000+len(code)+len(opcode)+4)))
        relative(b'\x48\x8d\x1d',0x30000)
        relative(b'\x48\x8d\x05',0x20000)
        code.extend(clobber)
        relative(b'\x48\x89\x05',0x30000)
        if second:
            relative(b'\x48\x8d\x05',0x21000)
            relative(b'\x48\x89\x05',0x30000)
        code.extend(b'\xc3')
        return bytes(code)

    def test_derived_constructor_vtable_is_final_write(self):
        result=decode_table_accessor(self.code(second=True),0x10000,0x40000)
        self.assertEqual(result['root_rva'],0x30000)
        self.assertEqual(result['constructor_vtable_writes'],[0x20000,0x21000])
        self.assertEqual(result['vtable_rva'],0x21000)

    def test_register_clobber_or_call_invalidates_vtable_candidate(self):
        for code in (b'\x31\xc0',b'\xe8\0\0\0\0'):
            with self.subTest(code=code), self.assertRaises(TableReadError):
                decode_table_accessor(self.code(clobber=code),0x10000,0x40000)

    def test_roots_outside_image_are_rejected(self):
        with self.assertRaises(TableReadError):decode_table_accessor(self.code(),0x10000,0x28000)

    def test_recorded_live_accessors_match_independent_saved_results(self):
        base=Path(__file__).resolve().parents[1]
        evidence=json.loads((base/'activity_table_accessors.json').read_text('utf-8'))
        for name, saved in evidence['tables'].items():
            with self.subTest(name=name):
                result=decode_table_accessor(bytes.fromhex(saved['code']),saved['rva'],427864064)
                self.assertEqual(result['root_rva'],saved['root_rva'])
                self.assertEqual(result['vtable_rva'],saved['vtable_rva'])
