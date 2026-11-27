import struct
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from aion.widget_switcher_index import read_widget_switcher_index,GETTER_BYTES,ATTRIBUTE_BYTES,HAS_GETTER_BYTES
from aion.reflection_fields import ReflectionError


class SwitcherGetterTests(unittest.TestCase):
    def setUp(self):
        self.memory={};self.base=0x140000000
        self.panel={'address':0x200000,'class_size':464}
        self.field=SimpleNamespace(address=0x300000,vtable=0x400000,kind='IntProperty',offset=416,count=1,stride=4,number=0)
        self.schema=SimpleNamespace(process=SimpleNamespace(base=self.base,image_size=0x10000),
            read=lambda address,size:bytes(self.memory[address+i] for i in range(size)),
            default_accessors=Mock(side_effect=ReflectionError('custom')))
        self.write(self.field.vtable+128,struct.pack('<Q',self.base+0x3000))
        self.write(self.base+0x3000,HAS_GETTER_BYTES)
        self.write(self.field.address+120,struct.pack('<Q',self.base+0x1000))
        getter=bytearray(GETTER_BYTES);struct.pack_into('<i',getter,25,0x2000-0x1000-29)
        self.write(self.base+0x1000,getter);self.write(self.base+0x2000,ATTRIBUTE_BYTES)
        self.write(self.panel['address']+424,struct.pack('<Q',0x500000))
        self.write(self.panel['address']+416,struct.pack('<i',2))
        self.write(0x500000+504,struct.pack('<i4xQI',0,0,0))

    def write(self,address,raw):self.memory.update((address+i,value) for i,value in enumerate(raw))
    def read(self):return read_widget_switcher_index(self.schema,self.panel,self.field)

    def test_verified_unbound_slate_index_overrides_stale_uobject_cache(self):self.assertEqual(self.read(),0)

    def test_absent_slate_uses_verified_getter_fallback(self):
        self.write(self.panel['address']+424,bytes(8))
        self.assertEqual(self.read(),2)

    def test_dynamic_binding_remains_blocked(self):
        self.write(0x500000+520,struct.pack('<I',1))
        with self.assertRaises(ReflectionError):self.read()

    def test_changed_getter_signature_is_rejected(self):
        self.memory[self.base+0x1000]=0
        with self.assertRaises(ValueError):self.read()

    def test_changed_slate_helper_uses_umg_property(self):
        # patch de 25/11/2026: auxiliar Slate mudou; vale a propriedade UMG (offset 416)
        self.memory[self.base+0x2000]=0
        self.assertEqual(self.read(),2)

    def test_unknown_property_offset_does_not_use_special_reader(self):
        self.field.offset=420
        with self.assertRaises(ReflectionError):self.read()
