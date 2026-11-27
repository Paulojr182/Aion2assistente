import struct
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from aion.native_gather_progress import gather_sequence_element,gather_player_animation
from aion.reflection_fields import ReflectionError


class GatherSequenceMetadataTests(unittest.TestCase):
    def setUp(self):
        self.memory={};self.field=SimpleNamespace(address=0x10000)
        self.schema=Mock()
        self.schema.read.side_effect=lambda address,size:bytes(self.memory[address+i] for i in range(size))
        self.schema.type_info.return_value=('ObjectProperty',9007199254740992,9007199321948161)
        self.schema.registry.class_info.return_value={'name':'UMGSequencePlayer'}
        self.write(self.field.address+112,struct.pack('<QQ',0,0x20000))
        raw=bytearray(72);struct.pack_into('<QQ',raw,8,0x30000,self.field.address)
        struct.pack_into('<ii',raw,48,1,8);struct.pack_into('<i',raw,68,0)
        self.write(0x20000,raw);self.write(0x20000+112,struct.pack('<Q',0x40000))

    def write(self,address,raw):self.memory.update((address+i,value) for i,value in enumerate(raw))
    def read(self):return gather_sequence_element(self.schema,self.field)

    def test_current_descriptor_at_120_is_bound_to_its_own_array(self):self.assertEqual(self.read(),0x20000)

    def test_legacy_descriptor_at_112_remains_checked(self):
        self.write(self.field.address+112,struct.pack('<QQ',0x20000,0))
        self.schema.type_info.return_value=('ObjectProperty',65536,67207169)
        self.assertEqual(self.read(),0x20000)

    def test_wrong_owner_or_declared_class_is_rejected(self):
        self.write(0x20000+16,struct.pack('<Q',0x99999))
        with self.assertRaises(ReflectionError):self.read()
        self.write(0x20000+16,struct.pack('<Q',self.field.address))
        self.schema.registry.class_info.return_value={'name':'Other'}
        with self.assertRaises(ReflectionError):self.read()

    def test_duplicate_owned_descriptors_are_ambiguous(self):
        self.write(self.field.address+112,struct.pack('<QQ',0x20000,0x20000))
        with self.assertRaises(ReflectionError):self.read()

    def test_unknown_element_shape_stays_blocked(self):
        self.write(0x20000+52,struct.pack('<i',16))
        with self.assertRaises(ReflectionError):self.read()


class GatherPlayerAnimationTests(unittest.TestCase):
    def test_current_and_legacy_animation_fields_are_explicitly_checked(self):
        for offset in (544,816):
            schema=Mock();schema.field.return_value=SimpleNamespace(kind='ObjectProperty',count=1,stride=8,number=0,offset=offset)
            player={'address':0x10000}
            self.assertIs(gather_player_animation(schema,player),schema.linked.return_value)
            schema.linked.assert_called_once_with(player,'UMGSequencePlayer','Animation',offset)

    def test_unknown_field_offset_stays_blocked(self):
        schema=Mock();schema.field.return_value=SimpleNamespace(kind='ObjectProperty',count=1,stride=8,number=0,offset=560)
        with self.assertRaises(ReflectionError):gather_player_animation(schema,{'address':0x10000})
        schema.linked.assert_not_called()

    def test_wrong_declared_field_type_stays_blocked(self):
        schema=Mock();schema.field.return_value=SimpleNamespace(kind='IntProperty',count=1,stride=8,number=0,offset=544)
        with self.assertRaises(ReflectionError):gather_player_animation(schema,{'address':0x10000})
