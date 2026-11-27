import json,struct,unittest
from pathlib import Path
from aion.target_code import check_code,called_rva
from aion.reflection_fields import ReflectionError


class TargetCodeTests(unittest.TestCase):
    def setUp(self):
        self.records={item['name']:item for item in json.loads((Path(__file__).resolve().parents[1]/'target_templates.json').read_text('utf-8'))}
        self.layout={'private_offset':9928,'source_rva':160368474}

    def test_reviewed_call_graph(self):
        for caller,callee in (('tick','wrapper'),('wrapper','source'),('visible','slate_reference')):
            item=self.records[caller];raw=bytes.fromhex(item['expected'])
            check_code(lambda rva,size:raw,427864064,item['old_rva'],item,self.layout)
            self.assertEqual(called_rva(raw,item['old_rva'],item,self.records[callee]['old_rva']),self.records[callee]['old_rva'])

    def test_original_complete_source_body(self):
        item=self.records['source'];raw=bytes.fromhex(item['expected'])
        check_code(lambda rva,size:raw,427864064,item['old_rva'],item,self.layout)
        self.assertEqual(len(item['private_operands']),11)

    def test_every_private_access_must_agree(self):
        item=self.records['source'];raw=bytearray(bytes.fromhex(item['expected']))
        struct.pack_into('<i',raw,item['private_operands'][-1],10040)
        with self.assertRaises(ReflectionError):check_code(lambda rva,size:bytes(raw),427864064,item['old_rva'],item,self.layout)

    def test_changed_visibility_mask_rejected(self):
        item=self.records['visible'];raw=bytearray(bytes.fromhex(item['expected']))
        offset=bytes(raw).index(bytes.fromhex('f6807c01000019'))+6;raw[offset]=1
        with self.assertRaises(ReflectionError):check_code(lambda rva,size:bytes(raw),427864064,item['old_rva'],item,self.layout)

    def test_absolute_jump_table_must_match_resource_layout(self):
        item=self.records['source'];raw=bytearray(bytes.fromhex(item['expected']))
        self.assertTrue(item['absolute_table_operands'])
        struct.pack_into('<I',raw,item['absolute_table_operands'][0],1)
        with self.assertRaises(ReflectionError):check_code(lambda rva,size:bytes(raw),427864064,item['old_rva'],item,self.layout)
