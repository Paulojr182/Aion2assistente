import struct
import json
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from aion.native_interactions import read_interaction_chain, observe_interactions
from aion.metadata_templates import MetadataRecoveryError
from aion.reflection_fields import ReflectionError


class InteractionChainTests(unittest.TestCase):
    def setUp(self):
        self.pawn = {'address': 0x10000, 'index': 1, 'serial': 2}
        self.action = {'address': 0x20000, 'index': 3, 'serial': 4, 'class_size': 160}
        self.raw = bytearray(160)
        struct.pack_into('<iI', self.raw, 40, 1, 2)
        struct.pack_into('<iI', self.raw, 48, -1, 0)
        self.raw[69] = 1
        self.raw[120] = 2
        struct.pack_into('<Q', self.raw, 128, 987)
        self.raw[136] = 5
        self.registry = Mock()
        self.registry.ancestry.side_effect = lambda obj: ([{'name': 'AionCharacter'}] if obj is self.pawn
            else [{'name': 'AionCharacterActionBase'}, {'name': 'AionCharacterAction_Interact'}])
        self.schema = Mock()
        self.schema.linked.side_effect = lambda obj,*args: self.action if obj is self.pawn else None
        self.schema.field.return_value = SimpleNamespace(kind='WeakObjectProperty',count=1,stride=8,offset=48)
        self.schema.read.side_effect = lambda address,size: bytes(self.raw[address-0x20000:address-0x20000+size])

    def parse(self):return read_interaction_chain(self.registry,self.schema,self.pawn)

    def test_lifecycle_and_complete_target_key_are_diagnostic_only(self):
        result = self.parse()
        self.assertEqual(result[0]['target'], (2,987,5))
        self.assertTrue(result[0]['client_started'])
        self.assertFalse(result[0]['client_ended'])
        self.assertFalse(result[0]['layout_code_validated'])

    def test_other_pawn_owner_is_rejected(self):
        struct.pack_into('<iI',self.raw,40,99,2)
        with self.assertRaises(ReflectionError):self.parse()

    def test_action_cycle_is_rejected(self):
        self.schema.linked.side_effect = lambda *args:self.action
        with self.assertRaises(ReflectionError):self.parse()

    def test_root_parent_must_be_empty(self):
        struct.pack_into('<iI',self.raw,48,33,44)
        with self.assertRaises(ReflectionError):self.parse()

    def test_non_boolean_lifecycle_is_rejected(self):
        self.raw[69] = 2
        with self.assertRaises(ReflectionError):self.parse()

    def test_parent_field_type_is_verified(self):
        self.schema.field.return_value.kind = 'ObjectProperty'
        with self.assertRaises(ReflectionError):self.parse()

    def test_absent_root_has_no_interactions(self):
        self.schema.linked.side_effect = None
        self.schema.linked.return_value = None
        self.assertEqual(self.parse(), ())

    def observe(self, *, invalid_code=False, mutate=False):
        base=Path(__file__).resolve().parents[1]
        definitions=json.loads((base/'interaction_code_templates.json').read_text('utf-8'))
        anchors=tuple((d['name'],d['old_rva'],bytes.fromhex(d['expected'])) for d in definitions)
        code={0x140000000+rva:raw for _,rva,raw in anchors}
        process=SimpleNamespace(base=0x140000000,image_size=427864064,session='test',
            read=lambda address,size: bytes(size) if invalid_code else code[address])
        self.registry.object.return_value=self.pawn
        player={'player_present':True,'roles':{'player':self.pawn,'session':{'index':50,'serial':60}}}
        if mutate:self.schema.verify.side_effect=lambda:code.update({next(iter(code)):b'changed'})
        with patch('aion.native_interactions.observe_player',return_value=player), \
             patch('aion.native_interactions.ObjectRegistry',return_value=self.registry), \
             patch('aion.native_interactions.ReflectionSchema',return_value=self.schema):
            return observe_interactions(process,{},base,anchors)

    def test_native_observer_requires_verified_code_for_receipt_eligibility(self):
        result=self.observe()
        self.assertTrue(result['layout_code_validated'])
        self.assertTrue(result['receipt_eligible'])
        self.assertTrue(result['actions'][0]['layout_code_validated'])
        self.assertFalse(result['game_actions_executed'])

    def test_divergent_code_prevents_private_field_reads(self):
        with self.assertRaises(MetadataRecoveryError):self.observe(invalid_code=True)
        self.schema.read.assert_not_called()

    def test_code_changed_before_publication_is_rejected(self):
        with self.assertRaises(MetadataRecoveryError):self.observe(mutate=True)
