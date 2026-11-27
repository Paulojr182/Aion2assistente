import struct
from types import SimpleNamespace
import unittest
from aion.reflection_fields import ReflectionSchema,ReflectionError


class ConditionalAccessorTests(unittest.TestCase):
    def setUp(self):
        self.memory={}
        def write(address,raw):self.memory.update((address+i,value) for i,value in enumerate(raw))
        self.write=write
        self.write(0x30000+120,struct.pack('<QQ',0x50000,0x50020))
        self.write(0x50000,bytes.fromhex('48837970000f95c0c3')+bytes(7))
        self.write(0x50020,b'\x32\xc0\xc3'+bytes(13))
        for address in (0x10000,0x11000):self.write(address+112,bytes(16))
        process=SimpleNamespace(base=0x40000,image_size=0x20000,
            read=lambda address,size:bytes(self.memory[address+i] for i in range(size)))
        self.schema=ReflectionSchema(SimpleNamespace(process=process,names=None))
        self.field=SimpleNamespace(address=0x10000,vtable=0x30000,
                                   name='ActiveWidgetIndex',kind='IntProperty',offset=416)

    def test_exact_conditional_hasgetter_with_zero_pointer_is_default(self):
        self.schema.default_accessors(self.field)
        self.schema.verify()

    def test_nonzero_custom_getter_stays_blocked(self):
        self.write(0x10000+112,struct.pack('<Q',0x60000))
        with self.assertRaises(ReflectionError):self.schema.default_accessors(self.field)

    def test_vtable_cache_does_not_authorize_another_property_custom_getter(self):
        self.schema.default_accessors(self.field)
        other=SimpleNamespace(**{**vars(self.field),'address':0x11000})
        self.write(other.address+112,struct.pack('<Q',0x60000))
        with self.assertRaises(ReflectionError):self.schema.default_accessors(other)

    def test_accessor_pointer_change_is_rejected_before_publication(self):
        self.schema.default_accessors(self.field)
        self.write(self.field.address+112,struct.pack('<Q',0x60000))
        with self.assertRaises(ReflectionError):self.schema.verify()
