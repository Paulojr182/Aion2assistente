import struct
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from aion.contextual_actions import read_contextual_action_map
from aion.native_contextual import read_selected_interaction, read_resolved_action
from aion.reflection_fields import ReflectionError


class ContextualMapTests(unittest.TestCase):
    def setUp(self):
        self.root=0x10000;self.storage=0x11000
        self.memory=bytearray(0x2000)
        self.write(self.root,'<Qii',self.storage,3,3)
        self.write(self.root+16,'<I',0b101)
        self.write(self.root+32,'<Qii',0,3,32)
        self.write(self.root+52,'<i',1)
        self.write(self.root+56,'<i',0)
        self.write(self.root+64,'<Qi',0,1)
        self.write(self.storage,'<BB2xi4x',66,197,2)
        self.write(self.storage+24,'<BB2xi4x',67,200,-1)

    def write(self,address,fmt,*values):
        raw=struct.pack(fmt,*values)
        self.memory[address-self.root:address-self.root+len(raw)]=raw

    def read(self,address,size):return bytes(self.memory[address-self.root:address-self.root+size])
    def parse(self):return read_contextual_action_map(self.read,self.root)

    def test_sparse_map_resolves_native_action_byte(self):self.assertEqual(self.parse(),{66:197,67:200})

    def test_cycle_and_free_slot_are_rejected(self):
        for following in (0,1):
            with self.subTest(following=following):
                self.write(self.storage+4,'<i',following)
                with self.assertRaises(ReflectionError):self.parse()

    def test_duplicate_action_is_rejected(self):
        self.write(self.storage+24,'<B',66)
        with self.assertRaises(ReflectionError):self.parse()

    def test_bitmap_must_match_declared_count(self):
        self.write(self.root+16,'<I',1)
        with self.assertRaises(ReflectionError):self.parse()

    def test_empty_map(self):
        self.memory[:80]=bytes(80)
        self.assertEqual(self.parse(),{})

    def test_changed_state_is_not_published(self):
        calls=0
        def read(address,size):
            nonlocal calls
            if address==self.root:
                calls+=1
                if calls>1:return bytes(size)
            return self.read(address,size)
        with self.assertRaises(ReflectionError):read_contextual_action_map(read,self.root)


class SelectedInteractionTests(unittest.TestCase):
    def setUp(self):
        self.session={'address':0x10000}
        self.system={'address':0x20000,'class_name':'TargetingSystem','class_size':576}
        self.raw=bytearray(576)
        struct.pack_into('<Q',self.raw,32,self.session['address'])
        self.raw[552]=1;self.raw[504]=2;self.raw[520]=9
        struct.pack_into('<Q',self.raw,512,123)
        self.schema=Mock()
        self.schema.linked.return_value=self.system
        self.schema.read.side_effect=lambda address,size:bytes(self.raw[address-0x20000:address-0x20000+size])

    def test_complete_selected_key_and_enabled_flag(self):
        self.assertEqual(read_selected_interaction(self.schema,self.session),((2,123,9),True))

    def test_disabled_selection_does_not_reuse_old_key(self):
        self.raw[552]=0
        self.assertEqual(read_selected_interaction(self.schema,self.session),(None,False))

    def test_wrong_owner_or_non_boolean_flag_is_rejected(self):
        self.raw[552]=2
        with self.assertRaises(ReflectionError):read_selected_interaction(self.schema,self.session)
        self.raw[552]=1
        struct.pack_into('<Q',self.raw,32,0x30000)
        with self.assertRaises(ReflectionError):read_selected_interaction(self.schema,self.session)

    def test_absent_system_is_explicit(self):
        self.schema.linked.return_value=None
        self.assertEqual(read_selected_interaction(self.schema,self.session),(None,False))

    def test_resolver_rejects_another_game_instance(self):
        self.system.update(class_name='AionInputSystem',class_size=1000)
        with self.assertRaises(ReflectionError):read_resolved_action(self.schema,{'address':0x99999})
