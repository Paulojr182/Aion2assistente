import unittest
from dataclasses import replace
from unittest.mock import Mock,patch
from aion.activity_adapter import LiveActivityDispatcher
from aion.macro_loop import MacroSnapshot,MacroTarget
from aion.native_gather_progress import GatherProgressFrame


class LiveDispatcherTests(unittest.TestCase):
    def setUp(self):
        self.snapshot=MacroSnapshot('character:1',0,100,100,False,None,player_identity=(10,20))
        self.transport=Mock()
        self.transport.snapshot.return_value=self.snapshot
        self.transport.collect.return_value=True
        self.transport.reader.session='process:1'
        self.entry={'identity':(10,30),'environment_key':'100','object_key':(2,123,9),
            'source':{'id':1080001,'name':'Od_01'},'mastery_requirement_met':True,
            'distance_engine_units':100.0,'interaction_range_engine_units':130.0}
        self.report={'session':'process:1','player_present':True,'player_identity':(10,20),
            'character_session_identity':(40,50),'targets':[self.entry]}
        self.context={'session':'process:1','player_identity':(10,20),'character_session_identity':(40,50),
            'dispatch_eligible':True,'prompt_verified':True,'layout_code_validated':True,
            'selection_enabled':True,'resolved_action':197,'selected_key':(2,123,9)}
        self.transport.reader.gather_sources.return_value=self.report
        self.transport.reader.contextual.return_value=self.context
        self.transport.reader.interactions.return_value={
            'session':'process:1','player_identity':(10,20),'character_session_identity':(40,50),
            'player_present':True,'layout_code_validated':True,'receipt_eligible':True,'actions':[]}
        self.transport.reader.gather_progress.return_value=GatherProgressFrame('process:1','progress_hidden')
        self.cancelled=False
        self.dispatcher=LiveActivityDispatcher(self.transport,cancelled=lambda:self.cancelled)

    def gather(self):return self.dispatcher.gather('env:100:10:30:1080001',session='character:1')

    def test_exact_verified_context_is_rechecked_before_collect(self):
        self.assertTrue(self.gather())
        self.assertEqual(self.transport.snapshot.call_count,2)
        self.transport.collect.assert_called_once_with(self.snapshot)

    def test_foreign_or_unverified_context_never_collects(self):
        for changes in ({'selected_key':(2,999,9)},{'prompt_verified':False},
                        {'layout_code_validated':False},{'resolved_action':66},
                        {'player_identity':(11,20)},{'session':'other'},
                        {'character_session_identity':None}):
            with self.subTest(changes=changes):
                self.transport.reader.contextual.return_value={**self.context,**changes}
                self.assertFalse(self.gather())
                self.transport.collect.assert_not_called()

    def test_unavailable_out_of_range_or_missing_resource_never_collects(self):
        for changes in ({'mastery_requirement_met':None},{'distance_engine_units':200},
                        {'object_key':None}):
            with self.subTest(changes=changes):
                self.report['targets']=[{**self.entry,**changes}]
                self.assertFalse(self.gather())
        self.report['targets']=[]
        self.assertFalse(self.gather())
        self.transport.collect.assert_not_called()

    def test_character_death_or_combat_after_context_read_prevents_collect(self):
        for changed in (replace(self.snapshot,player_health=0),replace(self.snapshot,scope='character:2'),
                        replace(self.snapshot,target=MacroTarget((1,2),10,10,True))):
            with self.subTest(changed=changed):
                self.transport.snapshot.side_effect=[self.snapshot,changed]
                self.assertFalse(self.gather())
        self.transport.collect.assert_not_called()

    def test_stop_during_context_read_wins(self):
        def contextual():
            self.cancelled=True
            return self.context
        self.transport.reader.contextual.side_effect=contextual
        self.assertFalse(self.gather())
        self.transport.collect.assert_not_called()

    def test_slow_context_read_is_not_dispatched(self):
        with patch('aion.activity_adapter.time.monotonic',side_effect=(1,2,3)):
            self.assertFalse(self.gather())
        self.transport.collect.assert_not_called()

    def test_expensive_discovery_requires_fresh_final_byte_reverification(self):
        self.context.update(verification_started_at=4.8,verified_at=4.9)
        with patch('aion.activity_adapter.time.monotonic',side_effect=(1.,5.,5.1,5.2)):
            self.assertTrue(self.gather())
        self.assertEqual(self.transport.reader.gather_sources.call_count,2)

    def test_old_or_future_final_verification_never_collects(self):
        for start,end in ((3.,3.1),(6.,6.1),(4.8,6.1)):
            self.context.update(verification_started_at=start,verified_at=end)
            with self.subTest(start=start),patch('aion.activity_adapter.time.monotonic',side_effect=(1.,5.,5.1)):
                self.assertFalse(self.gather())
        self.transport.collect.assert_not_called()

    def test_resource_changed_after_expensive_context_discovery_prevents_collect(self):
        changed={**self.report,'targets':[{**self.entry,'distance_engine_units':200}]}
        self.transport.reader.gather_sources.side_effect=[self.report,changed]
        self.assertFalse(self.gather())
        self.transport.collect.assert_not_called()

    def test_new_enemy_selection_blocks_movement(self):
        self.transport.snapshot.return_value=replace(self.snapshot,target=MacroTarget((1,2),10,10,True))
        self.assertFalse(self.dispatcher.navigate('node',direction=(1,0,0),session='character:1'))
        self.transport.movement_pulse.assert_not_called()

    def test_interaction_started_after_baseline_prevents_duplicate_collection(self):
        self.transport.reader.interactions.return_value['actions']=[{
            'target':(2,123,9),'client_started':True,'client_ended':False,
            'object_index':30,'serial_number':40,'layout_code_validated':True}]
        self.assertFalse(self.gather())
        self.transport.collect.assert_not_called()

    def test_visible_hud_or_changed_character_prevents_dispatch(self):
        self.transport.reader.gather_progress.return_value=GatherProgressFrame(
            'process:1','progress_visible',1080001,False,False,False)
        self.assertFalse(self.gather())
        self.transport.reader.gather_progress.return_value=GatherProgressFrame('process:1','progress_hidden')
        self.transport.reader.interactions.return_value['character_session_identity']=(99,50)
        self.assertFalse(self.gather())
        self.transport.collect.assert_not_called()


class FlightNavigationTests(unittest.TestCase):
    def setUp(self):
        LiveDispatcherTests.setUp(self)
        self.dispatcher=LiveActivityDispatcher(self.transport,flight_enabled=True,cancelled=lambda:self.cancelled)
        self.mode=1
        self.transport.reader.flight_state.side_effect=lambda:{'session':'process:1',
            'player_identity':(10,20),'movement':{'MovementMode':self.mode}}
        def position(point):return {'position_observed':True,'units':'engine_units',
            'position':point,'world':{'address':100,'index':2,'serial':3}}
        self.report['player_position']=position((0,0,0))
        self.entry['position']=position((300,0,400))
        self.entry['distance_engine_units']=500
        self.transport.flight_movement_pulse.return_value={'movement_pulse_completed':True}
        self.transport.movement_pulse.return_value={'movement_pulse_completed':True}
        def takeoff(snapshot):self.mode=5;return True
        self.transport.flight_takeoff.side_effect=takeoff

    def navigate(self):return self.dispatcher.navigate('env:100:10:30:1080001',direction=(1,0,0),session='character:1')

    def test_ground_high_target_requires_separate_takeoff_before_navigation(self):
        self.assertFalse(self.navigate())
        self.transport.flight_takeoff.assert_not_called()
        self.assertTrue(self.dispatcher.takeoff('env:100:10:30:1080001',session='character:1'))
        self.transport.flight_movement_pulse.assert_not_called()
        self.assertTrue(self.navigate())
        self.transport.flight_takeoff.assert_called_once()
        direction=self.transport.flight_movement_pulse.call_args.args[1]
        self.assertEqual(direction,(.6,0,.8))
        self.transport.movement_pulse.assert_not_called()

    def test_current_flight_never_toggles_takeoff_again(self):
        self.mode=5
        self.assertTrue(self.navigate())
        self.transport.flight_takeoff.assert_not_called()

    def test_ground_low_target_uses_planar_pulse(self):
        self.entry['position']['position']=(500,0,0)
        self.assertTrue(self.navigate())
        self.transport.flight_takeoff.assert_not_called()
        self.transport.movement_pulse.assert_called_once()

    def test_stop_during_takeoff_prevents_movement_pulse(self):
        def takeoff(snapshot):self.mode=5;self.cancelled=True;return True
        self.transport.flight_takeoff.side_effect=takeoff
        self.assertFalse(self.dispatcher.takeoff('env:100:10:30:1080001',session='character:1'))
        self.transport.flight_movement_pulse.assert_not_called()

    def test_takeoff_rejected_when_stamina_below_60_percent(self):
        self.transport.reader.flight_stamina_ratio = Mock(return_value=0.55)
        self.assertFalse(self.dispatcher.takeoff('env:100:10:30:1080001', session='character:1'))
        self.transport.flight_takeoff.assert_not_called()

    def test_takeoff_allowed_when_stamina_at_or_above_60_percent(self):
        self.transport.reader.flight_stamina_ratio = Mock(return_value=0.65)
        self.assertTrue(self.dispatcher.takeoff('env:100:10:30:1080001', session='character:1'))
        self.transport.flight_takeoff.assert_called_once()

