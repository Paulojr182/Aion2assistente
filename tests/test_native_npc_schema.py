import json,struct,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from aion.native_npc_schema import validate_npc_fields,find_npc_declarations
from aion.reflection_fields import ReflectionError


class NpcSchemaTests(unittest.TestCase):
    def setUp(self):
        self.definition=json.loads((Path(__file__).resolve().parents[1]/'npc_schema.json').read_text('utf-8'))
        self.fields=[SimpleNamespace(**field) for field in self.definition['fields']]

    def test_reviewed_fields_all_required(self):
        result=validate_npc_fields(self.fields,self.definition)
        self.assertEqual(len(result),16)
        self.assertEqual(next(field.offset for field in result if field.name=='bCanBeAttacked'),84)

    def test_missing_attackability_rejected(self):
        fields=[field for field in self.fields if field.name!='bCanBeAttacked']
        with self.assertRaises(ReflectionError):validate_npc_fields(fields,self.definition)

    def test_duplicate_field_rejected(self):
        with self.assertRaises(ReflectionError):validate_npc_fields(self.fields+self.fields[:1],self.definition)

    def test_wrong_bool_shape_rejected(self):
        field=next(field for field in self.fields if field.name=='bCanBeAttacked');field.kind='ByteProperty'
        with self.assertRaises(ReflectionError):validate_npc_fields(self.fields,self.definition)

    def test_changed_offset_rejected(self):
        self.fields[0].offset+=8
        with self.assertRaises(ReflectionError):validate_npc_fields(self.fields,self.definition)


class NpcDiscoveryTests(unittest.TestCase):
    def fixture(self):
        slots=bytearray(72)
        for index,address in enumerate((0x30000,0x40000,0x50000)):struct.pack_into('<Q',slots,index*24,address)
        objects={}
        for address,name_index in ((0x30000,1),(0x40000,1),(0x50000,2)):
            raw=bytearray(40);struct.pack_into('<II',raw,24,name_index,0);objects[address]=bytes(raw)
        def read(address,size):
            if address==0x10000:return struct.pack('<Q',0x20000)
            if address==0x20000:return bytes(slots[:size])
            return objects[address][:size]
        self.names=SimpleNamespace(resolve=lambda index:'NpcDataTableItem' if index==2 else 'Other')
        registry=SimpleNamespace(process=SimpleNamespace(read=read),count=3,chunks=0x10000,
            names=SimpleNamespace(pool=0x60000),object=lambda address:{'address':address,'class_name':'ScriptStruct'})
        return registry

    def test_candidate_validated_and_repeated_names_cached(self):
        registry=self.fixture()
        with patch('aion.native_npc_schema.NamePoolReader',return_value=self.names) as factory:
            matches,scanned,used,truncated=find_npc_declarations(registry,{'name':'NpcDataTableItem'})
        self.assertEqual(matches,[{'address':0x50000,'class_name':'ScriptStruct'}])
        self.assertEqual(factory.call_count,2);self.assertEqual(scanned,3);self.assertFalse(truncated)

    def test_search_budget_exhaustion_reported_as_error(self):
        registry=self.fixture()
        with self.assertRaisesRegex(ReflectionError,'Orçamento'):
            find_npc_declarations(registry,{'name':'NpcDataTableItem'},max_bytes=32)

    def test_search_extent_explicitly_reported(self):
        registry=self.fixture()
        with patch('aion.native_npc_schema.NamePoolReader',return_value=self.names):
            matches,scanned,used,truncated=find_npc_declarations(registry,{'name':'NpcDataTableItem'},max_slots=2)
        self.assertEqual(matches,[]);self.assertEqual(scanned,2);self.assertTrue(truncated)
