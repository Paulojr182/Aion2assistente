import struct,unittest
from types import SimpleNamespace
from aion.reflection_fields import ReflectionSchema,ReflectionError
from test_reflection_fields import SchemaMemory


class ReflectedEnumTests(unittest.TestCase):
    def setUp(self):
        self.memory=SchemaMemory();self.schema=ReflectionSchema(self.memory)
        self.enum=0x18000;self.storage=0x19000
        self.memory.names_map.update({3:'ENpcType',4:'ENpcType::Monster',5:'ENpcType::Npc'})
        self.memory.pack(self.memory.property+112,'<QQ',0x1a000,self.enum)
        self.memory.pack(self.enum+24,'<II',3,0)
        self.memory.pack(self.enum+64,'<Qii',self.storage,2,2)
        self.memory.pack(self.storage,'<IIqIIq',4,0,1,5,0,2)
        self.memory.object=lambda address:{'class_name':'Enum','class_size':104}
        self.field=SimpleNamespace(address=self.memory.property,kind='EnumProperty',count=1,stride=1,vtable=self.memory.vtable)

    def test_named_enum_values_observed(self):
        result=self.schema.enum_values(self.field)
        self.assertEqual(result['name'],'ENpcType')
        self.assertEqual(result['entries'][0],{'name':'ENpcType::Monster','value_decimal':'1'})
        self.schema.verify()

    def test_invalid_array_extent_rejected(self):
        self.memory.pack(self.enum+72,'<ii',513,513)
        with self.assertRaises(ReflectionError):self.schema.enum_values(self.field)

    def test_wrong_enum_class_rejected(self):
        self.memory.object=lambda address:{'class_name':'Object','class_size':40}
        with self.assertRaises(ReflectionError):self.schema.enum_values(self.field)

    def test_enum_values_changed_before_publication_rejected(self):
        self.schema.enum_values(self.field);self.memory.pack(self.storage+8,'<q',77)
        with self.assertRaises(ReflectionError):self.schema.verify()

    def test_duplicate_labels_rejected(self):
        self.memory.pack(self.storage+16,'<I',4)
        with self.assertRaises(ReflectionError):self.schema.enum_values(self.field)
