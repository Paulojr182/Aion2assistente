import copy
import unittest
from dataclasses import replace
from aion.activity_adapter import LiveActivityObserver,ActivityAdapter
from aion.activities import ActivityPolicy
from aion.macro_loop import MacroSnapshot
from aion.native_gather_progress import GatherProgressFrame
from aion.native_player import RegistryChanged


class OwnedGatherReader:
    session='process:1'
    def __init__(self):
        self.now=1.;self.active=False;self.visible=False;self.failure=False;self.quantity=5
        self.present=True;self.full=False;self.foreign=False
        self.actor=(10,20);self.key=(2,123,9)
    def identity(self):return {'player_present':True,'session':self.session,'player_identity':(1,2),
                               'character_session_identity':(3,4)}
    def snapshot(self):return MacroSnapshot('character:1',self.now,100,100,False,None,player_identity=(1,2))
    def gather_sources(self):
        targets=[]
        if self.present:targets=[{'identity':self.actor,'environment_key':str(self.key[1]),'object_key':self.key,
            'source':{'id':1080001,'name':'Od_01'},'mastery_requirement_met':True,
            'distance_engine_units':100.,'interaction_range_engine_units':130.}]
        return {**self.identity(),'targets':targets}
    def inventory(self):return {**self.identity(),'read_consistency_verified':True,'inventory_capacity_observed':True,
        'primary_bag_domain_classified':True,'primary_bag_domain':1,'observed_domains':[1,2,4,8,128],
        'capacity':1 if self.full else 10,'used_slots':1,'free_slots':0 if self.full else 9,
        'items':[{'domain':1,'instance_id':100,'definition_id':123,'quantity':self.quantity}]}
    def gather_progress(self):
        if not self.visible:return GatherProgressFrame(self.session,'progress_hidden')
        return GatherProgressFrame(self.session,'progress_visible',1080001,self.failure,False,self.failure)
    def interactions(self):
        actions=[]
        if self.active:actions=[{'target':(2,999,9) if self.foreign else self.key,
            'client_started':True,'client_ended':False,'object_index':30,'serial_number':40,
            'layout_code_validated':True}]
        return {**self.identity(),'receipt_eligible':True,'layout_code_validated':True,'actions':actions}


class OwnedDispatcher:
    requires_gather_evidence=True
    def __init__(self):self.calls=[]
    def gather(self,target_id,*,session):self.calls.append((target_id,session));return True


class LiveGatherObserverTests(unittest.TestCase):
    def setUp(self):
        self.reader=OwnedGatherReader();self.dispatcher=OwnedDispatcher()
        self.policy=ActivityPolicy('gathering');self.policy.start()
        self.observer=LiveActivityObserver(self.reader)
        self.adapter=ActivityAdapter(self.policy,self.observer,self.dispatcher)

    def tick(self,time):self.reader.now=time;return self.adapter.tick(time)

    def test_native_observations_confirm_one_extraction_then_allow_another_resource(self):
        first=self.tick(1)
        self.assertEqual(first.operation,'gather')
        self.reader.active=True;self.reader.visible=True
        self.assertIsNone(self.tick(2))
        self.assertEqual(len(self.dispatcher.calls),1)
        self.reader.active=False;self.reader.visible=False;self.reader.present=False;self.reader.quantity=6
        self.assertIsNone(self.tick(3))
        self.assertEqual(self.adapter.completed_gathers,{first.argument:1})
        self.reader.present=True;self.reader.actor=(11,21);self.reader.key=(2,456,9)
        second=self.tick(4)
        self.assertEqual(second.operation,'gather')
        self.assertNotEqual(first.argument,second.argument)
        self.assertEqual(len(self.dispatcher.calls),2)
        self.assertIsNone(self.tick(5))
        self.assertEqual(len(self.dispatcher.calls),2)

    def test_full_bag_blocks_extraction_from_real_observation(self):
        self.reader.full=True
        self.assertIsNone(self.tick(1))
        self.assertEqual(self.dispatcher.calls,[])
        self.assertEqual(self.policy.status,'Inventário cheio')

    def test_foreign_interaction_waits_until_it_ends(self):
        self.reader.active=True;self.reader.foreign=True
        self.assertIsNone(self.tick(1))
        self.assertEqual(self.dispatcher.calls,[])
        self.reader.active=False
        self.assertEqual(self.tick(2).operation,'gather')

    def test_observed_native_failure_stops_without_retry(self):
        self.tick(1)
        self.reader.active=True;self.reader.visible=True
        self.tick(2)
        self.reader.failure=True;self.reader.quantity=6
        self.assertIsNone(self.tick(3))
        self.assertFalse(self.policy.running)
        self.assertIn('falhou',self.policy.status)
        self.tick(4)
        self.assertEqual(len(self.dispatcher.calls),1)


class HudOnlyIntegrationTests(unittest.TestCase):
    def setUp(self):
        class Reader(OwnedGatherReader):
            success=False
            def inventory(self):raise AssertionError('HUD-only must not read stale inventory signatures')
            def gather_progress(self):
                frame=super().gather_progress()
                if self.success and self.visible:
                    return replace(frame,finalizing=True,success_animation_playing=True)
                return frame
        self.reader=Reader();self.dispatcher=OwnedDispatcher()
        self.policy=ActivityPolicy('gathering');self.policy.start()
        observer=LiveActivityObserver(self.reader,confirmation='hud')
        self.adapter=ActivityAdapter(self.policy,observer,self.dispatcher,confirmation='hud')

    def tick(self,time):self.reader.now=time;return self.adapter.tick(time)

    def test_full_hud_flow_without_inventory_and_continue_to_next_source(self):
        first=self.tick(1)
        self.assertEqual(first.operation,'gather')
        self.reader.active=True;self.reader.visible=True
        self.assertIsNone(self.tick(2))
        self.reader.success=True
        self.assertIsNone(self.tick(3))
        self.assertEqual(self.adapter.completed_gathers,{})
        self.reader.active=False;self.reader.visible=False;self.reader.present=False
        self.assertIsNone(self.tick(4))
        self.assertEqual(self.adapter.completed_gathers,{first.argument:1})
        self.assertEqual(self.adapter.last_collection_result,'hud_success')
        self.reader.success=False;self.reader.present=True
        self.reader.actor=(11,21);self.reader.key=(2,456,9)
        self.assertEqual(self.tick(5).operation,'gather')
        self.assertEqual(len(self.dispatcher.calls),2)

    def test_missing_result_stops_without_repeating_extraction(self):
        self.tick(1);self.reader.active=True;self.reader.visible=True;self.tick(2)
        self.reader.active=False;self.reader.visible=False
        self.assertIsNone(self.tick(3))
        self.assertFalse(self.policy.running)
        self.tick(4)
        self.assertEqual(len(self.dispatcher.calls),1)

    def test_foreign_action_stops_pending_attempt(self):
        self.tick(1);self.reader.active=True;self.reader.visible=True;self.reader.foreign=True
        self.assertIsNone(self.tick(2))
        self.assertFalse(self.policy.running)
        self.assertEqual(self.adapter.last_collection_result,'unconfirmed')

    def test_one_collection_limit_prevents_next_dispatch_in_same_tick(self):
        self.adapter.cancelled=lambda:bool(self.adapter.completed_gathers)
        first=self.tick(1)
        self.reader.active=True;self.reader.visible=True;self.tick(2)
        self.reader.success=True;self.tick(3)
        self.reader.active=False;self.reader.visible=False
        self.tick(4)
        self.assertEqual(self.adapter.completed_gathers,{first.argument:1})
        self.assertEqual(len(self.dispatcher.calls),1)
        self.assertFalse(self.policy.running)

    def test_slow_revalidation_uses_final_predispatch_baseline_with_original_timestamp(self):
        self.reader.now=10
        def gather(target_id,*,session):
            self.dispatcher.last_gather_baseline=(self.reader.interactions(),self.reader.gather_progress(),10.6)
            self.dispatcher.last_gather_dispatched_at=10.7
            self.reader.now=11.2
            self.dispatcher.calls.append((target_id,session))
            return True
        self.dispatcher.gather=gather
        self.adapter.clock=lambda:self.reader.now
        self.adapter.tick(10)
        attempt=self.adapter.hud_attempt[1]
        self.assertEqual(attempt.last_observed_at,10.6)
        self.assertEqual(attempt.submitted_at,11.2)
        self.assertEqual(len(self.dispatcher.calls),1)

    def test_changed_registry_discards_capture_and_retries_read_without_duplicate_dispatch(self):
        original=self.reader.gather_sources;attempts=[]
        def sources():
            attempts.append(1)
            if len(attempts)==1:raise RegistryChanged('changed')
            return original()
        self.reader.gather_sources=sources
        self.assertEqual(self.tick(1).operation,'gather')
        self.assertEqual(len(self.dispatcher.calls),1)
        self.assertEqual(len(attempts),3)  # failed capture, replacement, pre-dispatch verification

    def test_persistent_registry_change_stays_bounded_and_never_dispatches(self):
        attempts=[]
        def sources():attempts.append(1);raise RegistryChanged('changed')
        self.reader.gather_sources=sources
        with self.assertRaises(RegistryChanged):self.tick(1)
        self.assertEqual(len(attempts),2)
        self.assertEqual(self.dispatcher.calls,[])
