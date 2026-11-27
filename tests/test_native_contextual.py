import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from aion.native_contextual import observe_contextual,REQUIRED_CONTEXTUAL_ANCHORS
from aion.metadata_templates import MetadataRecoveryError


class NativeContextualTests(unittest.TestCase):
    def setUp(self):
        self.base=Path(__file__).resolve().parents[1]
        definitions=json.loads((self.base/'interaction_code_templates.json').read_text('utf-8'))
        self.anchors=tuple((d['name'],d['old_rva'],bytes.fromhex(d['expected'])) for d in definitions
                           if d['name'] in REQUIRED_CONTEXTUAL_ANCHORS)
        self.code={0x140000000+rva:raw for _,rva,raw in self.anchors}
        self.process=SimpleNamespace(base=0x140000000,image_size=427864064,session='s:1',
                                     read=lambda address,size:self.code[address])
        self.pawn={'address':0x10000,'index':1,'serial':2,'class_address':0x50000}
        self.session={'address':0x20000,'index':3,'serial':4}
        self.game={'address':0x30000,'index':5,'serial':6}
        self.player={'player_present':True,'roles':{'player':self.pawn,'session':self.session,'game_instance':self.game}}
        self.registry=Mock()
        self.registry.object.side_effect=lambda address:self.session if address==0x20000 else self.game
        self.schema=Mock()

    def observe(self, *, enabled=True, action=197, matches=1, mutate=False):
        if mutate:self.schema.verify.side_effect=lambda:self.code.update({next(iter(self.code)):b'changed'})
        with patch('aion.native_contextual.observe_player',return_value=self.player), \
             patch('aion.native_contextual.ObjectRegistry',return_value=self.registry), \
             patch('aion.native_contextual.ReflectionSchema',return_value=self.schema), \
             patch('aion.native_contextual.read_selected_interaction',return_value=((2,123,9),enabled)), \
             patch('aion.native_contextual.read_resolved_action',return_value=action), \
             patch('aion.native_contextual.dialog_roots',return_value=[{'address':0x40000}]), \
             patch('aion.native_contextual.matching_interaction_prompts',return_value=tuple(
                 {'widget_identity':(10+i,20),'button_identity':(30+i,40)} for i in range(matches))) as prompts:
            report=observe_contextual(self.process,{},self.base,self.anchors,{},[])
            return report,prompts.call_count

    def test_verified_key_action_and_prompt_enable_only_the_observed_context(self):
        report,calls=self.observe()
        self.assertEqual(calls,1)
        self.assertTrue(report['dispatch_eligible'])
        self.assertTrue(report['prompt_verified'])
        self.assertEqual(report['selected_key'],(2,123,9))
        self.assertEqual(report['player_identity'],(1,2))
        self.assertFalse(report['game_actions_executed'])

    def test_disabled_selection_and_unreviewed_action_do_not_read_prompts(self):
        for changes in ({'enabled':False},{'action':66},{'action':None}):
            with self.subTest(changes=changes):
                report,calls=self.observe(**changes)
                self.assertFalse(report['dispatch_eligible'])
                self.assertEqual(calls,0)

    def test_missing_or_ambiguous_prompt_cannot_authorize_dispatch(self):
        for count in (0,2):
            with self.subTest(count=count):
                report,_=self.observe(matches=count)
                self.assertFalse(report['dispatch_eligible'])

    def test_changed_code_before_publication_invalidates_context(self):
        with self.assertRaises(MetadataRecoveryError):self.observe(mutate=True)
