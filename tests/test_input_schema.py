import unittest
from types import SimpleNamespace
from test_reflection_fields import SchemaMemory
from aion.reflection_fields import ReflectionSchema,ReflectionError
from aion.input_schema import struct_metadata


class InputStructTests(unittest.TestCase):
    def setUp(self):
        self.memory=SchemaMemory();self.schema=ReflectionSchema(self.memory)
        self.descriptor=0x18000;self.memory.names_map[3]='Key'
        self.memory.pack(self.memory.property+112,'<Q',self.descriptor)
        self.memory.pack(self.descriptor+24,'<II',3,0)
        self.memory.pack(self.descriptor+88,'<ii',24,8)
        self.memory.object=lambda address:{'class_name':'ScriptStruct'}
        self.field=SimpleNamespace(kind='StructProperty',count=1,stride=24,address=self.memory.property)
    def test_native_key_struct_extent_matches_property(self):
        result=struct_metadata(self.memory,self.schema,self.field)
        self.assertEqual((result['name'],result['size']),('Key',24));self.schema.verify()
    def test_mismatched_struct_size_rejected(self):
        self.memory.pack(self.descriptor+88,'<i',32)
        with self.assertRaises(ReflectionError):struct_metadata(self.memory,self.schema,self.field)
    def test_invalid_alignment_rejected(self):
        self.memory.pack(self.descriptor+92,'<i',3)
        with self.assertRaises(ReflectionError):struct_metadata(self.memory,self.schema,self.field)
    def test_non_script_struct_rejected(self):
        self.memory.object=lambda address:{'class_name':'Object'}
        with self.assertRaises(ReflectionError):struct_metadata(self.memory,self.schema,self.field)
