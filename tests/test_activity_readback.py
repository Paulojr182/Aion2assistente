import unittest
from types import SimpleNamespace
from unittest.mock import patch
from aion.activity_readback import ActivityReadback, ACTIVITY_READ_TASKS
from aion.native_gather_progress import GatherProgressFrame
from aion.reader_protocol import parse_request
import json


class ActivityReadbackTests(unittest.TestCase):
    def setUp(self):
        self.reader = ActivityReadback('.')
        self.process = SimpleNamespace(session='s:1')
        self.roots = {'validated': True}

    def test_fixed_tasks_are_accepted_without_parameters(self):
        for task in ACTIVITY_READ_TASKS:
            with self.subTest(task=task):
                raw=json.dumps({'id':'a'*32,'task':task}).encode()
                self.assertEqual(parse_request(raw)['task'],task)
                with self.assertRaises(ValueError):
                    parse_request(json.dumps({'id':'a'*32,'task':task,'address':123}).encode())

    def test_gather_report_limits_preserve_total_and_unknown_states(self):
        report={'targets':list(range(40)),'game_actions_executed':False}
        with patch('aion.activity_readback.observe_gather_sources',return_value=report), \
             patch('aion.activity_readback.recover_gather_source_profile',return_value='verified'):
            result=self.reader.observe(self.process,self.roots,'gather_sources')
        self.assertEqual(len(result['targets']),32)
        self.assertEqual(result['targets_total'],40)
        self.assertTrue(result['targets_truncated'])
        self.assertEqual(len(report['targets']),40)

    def test_interaction_diagnostic_remains_ineligible_for_receipts(self):
        report={'actions':[],'layout_code_validated':False,'receipt_eligible':False}
        with patch('aion.activity_readback.observe_interactions',return_value=report), \
             patch('aion.activity_readback.recover_interaction_code',return_value=('verified',)):
            self.assertIs(self.reader.observe(self.process,self.roots,'interactions'),report)

    def test_session_change_discards_cached_anchors(self):
        self.reader.session='s:0'
        self.reader.inventory_anchors=('old',)
        self.reader.visibility={'old':True}
        self.reader.quest_anchors=('old',)
        with patch('aion.activity_readback.observe_interactions',return_value={}), \
             patch('aion.activity_readback.recover_interaction_code',return_value=('verified',)):
            self.reader.observe(self.process,self.roots,'interactions')
        self.assertIsNone(self.reader.inventory_anchors)
        self.assertIsNone(self.reader.visibility)
        self.assertIsNone(self.reader.quest_anchors)

    def test_quest_code_recovered_once_per_session(self):
        with patch('aion.activity_readback.recover_quest_code',return_value=('verified',)) as recover, \
             patch('aion.activity_readback.observe_quests',return_value={'records':[]}):
            self.reader.observe(self.process,self.roots,'quests')
            self.reader.observe(self.process,self.roots,'quests')
            self.assertEqual(recover.call_count,1)
            self.process.session='s:2'
            self.reader.observe(self.process,self.roots,'quests')
            self.assertEqual(recover.call_count,2)

    def test_inventory_combines_cached_bag_code_with_complete_inventory_read(self):
        self.process.image_size=100
        definitions=[{'name':'owned-test','old_rva':0,'expected':'00','operands':[],'radius':0}]
        with patch.object(self.reader,'load',return_value=definitions), \
             patch('aion.activity_readback.recover_code_anchors',return_value=('inventory',)) as recover, \
             patch('aion.activity_readback.recover_bag_code',return_value=('bag',)) as bag, \
             patch('aion.activity_readback.observe_inventory_with_bag',return_value={
                 'items':[],'free_slots':5,'inventory_capacity_observed':True}) as observe:
            result=self.reader.observe(self.process,self.roots,'inventory')
            self.reader.observe(self.process,self.roots,'inventory')
        self.assertEqual(result['free_slots'],5)
        self.assertEqual(recover.call_count,1)
        self.assertEqual(bag.call_count,1)
        self.assertEqual(observe.call_args.args[-2:],(('inventory',),('bag',)))

    def test_missing_roots_or_unknown_tasks_are_rejected(self):
        with self.assertRaises(ValueError):self.reader.observe(self.process,{},'inventory')
        with self.assertRaises(ValueError):self.reader.observe(self.process,self.roots,'execute')

    def test_progress_is_data_only(self):
        with patch.object(self.reader,'load',return_value={}), \
             patch('aion.activity_readback.recover_visibility',return_value={}), \
             patch('aion.activity_readback.recover_gather_progress_code',return_value=('verified',)), \
             patch('aion.activity_readback.observe_gather_progress',
                   return_value=GatherProgressFrame('s:1','progress_hidden')):
            report=self.reader.observe(self.process,self.roots,'gather_progress')
        self.assertFalse(report['game_actions_executed'])
        self.assertEqual(report['stage'],'progress_hidden')

    def test_flight_diagnostic_bounds_code_analysis_without_approving_transition(self):
        row={'name':'FlightFunction','code':'90'*512,'analysis':{
            'entry_instructions':[{'line':'x'}]*100,'direct_calls':[{'target_rva':1}]*100,
            'movement_mode_write_candidates':[{'rva':1}]*20,
            'flight_transition_verified':False,'game_actions_executed':False}}
        report={'functions':[row]*20,'game_actions_executed':False,'approved_in_game':False}
        with patch('aion.activity_readback.discover_flight_functions',return_value=report):
            result=self.reader.observe(self.process,self.roots,'flight_functions')
        self.assertEqual(len(result['functions']),8)
        self.assertTrue(result['functions_truncated'])
        self.assertLess(len(json.dumps(result).encode()),60000)
        analysis=result['functions'][0]['analysis']
        self.assertNotIn('entry_instructions',analysis)
        self.assertTrue(analysis['direct_calls_truncated'])
        self.assertFalse(analysis['flight_transition_verified'])

    def test_flight_binding_diagnostic_keeps_signature_failure_and_never_approves_dispatch(self):
        def observe(*args,action_name):
            if action_name=='Move_Fly':raise ValueError('signature changed')
            return {'bindings':[],'game_actions_executed':False}
        with patch.object(self.reader,'load',return_value=[]), \
             patch('aion.activity_readback.observe_action_bindings',side_effect=observe) as observe:
            result=self.reader.observe(self.process,self.roots,'flight_bindings')
        self.assertEqual(observe.call_count,3)
        self.assertFalse(result['actions']['Move_Fly']['ok'])
        self.assertIn('signature',result['actions']['Move_Fly']['error'])
        self.assertFalse(result['flight_dispatch_approved'])

    def test_axis_diagnostic_channel_is_fixed_and_never_approves_handlers(self):
        with patch.object(self.reader,'load',return_value=[]), \
             patch('aion.activity_readback.observe_action_bindings',return_value={
                 'bindings':[],'game_actions_executed':False}) as observe:
            result=self.reader.observe(self.process,self.roots,'movement_axis_bindings')
        self.assertEqual(observe.call_count,4)
        self.assertTrue(all(call.kwargs['diagnostic_only'] is True for call in observe.call_args_list))
        self.assertEqual({call.kwargs['action_name'] for call in observe.call_args_list},{'Move_Forward','Move_Right','Camera_RotateX','Camera_RotateY'})
        self.assertFalse(result['axis_dispatch_approved'])
        self.assertFalse(result['game_actions_executed'])
