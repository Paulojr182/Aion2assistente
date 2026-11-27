import json,struct,unittest
from pathlib import Path
from aion.resource_layout import validate_resource_code,ResourceLayoutError


class ResourceLayoutTests(unittest.TestCase):
    def fixture(self,delta=0,private_offset=9928):
        self.definitions=json.loads((Path(__file__).resolve().parents[1]/'resource_templates.json').read_text('utf-8'))
        self.code={item['old_rva']+delta:bytes.fromhex(item['expected']) for item in self.definitions}
        self.source=next(item['old_rva'] for item in self.definitions if item['name']=='actor_source')+delta
        source_item=next(item for item in self.definitions if item['name']=='actor_source')
        source_raw=bytearray(self.code[self.source])
        struct.pack_into('<i',source_raw,44,struct.unpack_from('<i',source_raw,44)[0]-delta)
        struct.pack_into('<I',source_raw,54,struct.unpack_from('<I',source_raw,54)[0]+delta)
        self.code[self.source]=bytes(source_raw)
        self.code[self.source+498]=b''.join(struct.pack('<I',value[0]+delta) for value in struct.iter_unpack('<I',bytes.fromhex(source_item['jump_table_expected'])))
        self.code[self.source+63]=bytes.fromhex('488b86')+struct.pack('<i',private_offset)+bytes.fromhex('4c8d98b0000000')
        def read(rva,size):
            raw=self.code[rva]
            self.assertEqual(len(raw),size)
            return raw
        return read

    def test_original_code_contract(self):
        result=validate_resource_code(self.fixture(),427864064,self.source,self.definitions)
        self.assertEqual(result['private_offset'],9928)
        self.assertFalse(result['gameplay_profile_promoted'])

    def test_relocation_and_new_private_offset(self):
        result=validate_resource_code(self.fixture(4096,10040),427864064,self.source,self.definitions)
        self.assertEqual(result['private_offset'],10040)

    def test_changed_lookup_rejected(self):
        read=self.fixture();rva=next(item['old_rva'] for item in self.definitions if item['name']=='lookup')
        raw=self.code[rva];self.code[rva]=bytes([raw[0]^1])+raw[1:]
        with self.assertRaises(ResourceLayoutError):validate_resource_code(read,427864064,self.source,self.definitions)

    def test_divergent_resource_calls_rejected(self):
        read=self.fixture();rva=next(item['old_rva'] for item in self.definitions if item['name']=='health')
        raw=bytearray(self.code[rva]);struct.pack_into('<i',raw,6,struct.unpack_from('<i',raw,6)[0]+1);self.code[rva]=bytes(raw)
        with self.assertRaises(ResourceLayoutError):validate_resource_code(read,427864064,self.source,self.definitions)

    def test_private_offset_alignment_rejected(self):
        with self.assertRaises(ResourceLayoutError):validate_resource_code(self.fixture(private_offset=9929),427864064,self.source,self.definitions)

    def test_changed_resource_key_rejected(self):
        read=self.fixture();rva=next(item['old_rva'] for item in self.definitions if item['name']=='mana')
        raw=bytearray(self.code[rva]);raw[1]=3;self.code[rva]=bytes(raw)
        with self.assertRaises(ResourceLayoutError):validate_resource_code(read,427864064,self.source,self.definitions)

    def test_changed_dispatch_table_rejected(self):
        read=self.fixture();raw=bytearray(self.code[self.source+498]);raw[0]^=1;self.code[self.source+498]=bytes(raw)
        with self.assertRaises(ResourceLayoutError):validate_resource_code(read,427864064,self.source,self.definitions)
