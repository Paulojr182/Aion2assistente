import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from aion.native_quests import observe_quests
from aion.metadata_templates import MetadataRecoveryError


class NativeQuestPublicationTests(unittest.TestCase):
    def observe(self,player,system=None,changed=False,records=()):
        process=SimpleNamespace(base=0,image_size=1000,session='process',read=Mock())
        registry=Mock();schema=Mock()
        registry.object.return_value={'address':100}
        schema.linked.return_value=system
        with patch('aion.native_quests.validate_captured_anchors',return_value=()), \
             patch('aion.native_quests.observe_player',return_value=player), \
             patch('aion.native_quests.ObjectRegistry',return_value=registry), \
             patch('aion.native_quests.ReflectionSchema',return_value=schema), \
             patch('aion.native_quests.read_quest_records',return_value=records), \
             patch('aion.native_quests.verify_code_anchors',
                   side_effect=MetadataRecoveryError('changed') if changed else None) as verify:
            result=observe_quests(process,{},Path(__file__).resolve().parents[1],())
            verify.assert_called_once()
            return result

    def player(self):
        return {'player_present':True,'roles':{
            'player':{'index':1,'serial':2},
            'session':{'address':100,'index':3,'serial':4}}}

    def test_no_player_still_rechecks_code(self):
        with self.assertRaises(MetadataRecoveryError):
            self.observe({'player_present':False},changed=True)

    def test_absent_system_still_rechecks_code(self):
        with self.assertRaises(MetadataRecoveryError):self.observe(self.player(),changed=True)

    def test_absent_system_report_has_character_scope(self):
        result=self.observe(self.player())
        self.assertEqual(result['player_identity'],(1,2))
        self.assertEqual(result['character_session_identity'],(3,4))

    def test_empty_index_does_not_claim_definition_resolution(self):
        result=self.observe(self.player(),{'class_name':'QuestSystem','class_size':128,'address':200})
        self.assertFalse(result['definition_ids_resolved'])
        self.assertFalse(result['game_actions_executed'])
