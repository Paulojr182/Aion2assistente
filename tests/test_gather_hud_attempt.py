from dataclasses import replace
import unittest
from aion.gather_hud_attempt import GatherHudAttempt
from aion.native_gather_progress import GatherProgressFrame


class HudAttemptTests(unittest.TestCase):
    def setUp(self):
        self.report={'session':'s','player_present':True,'layout_code_validated':True,
            'receipt_eligible':True,'player_identity':[1,2],
            'character_session_identity':[3,0],'actions':[]}
        self.idle=GatherProgressFrame(session='s',stage='progress_hidden')
        self.active=replace(self.idle,stage='progress_visible',source_id=7,finalizing=False,
            success_animation_playing=False,failure_animation_playing=False)
        self.action={'target':[1,99,0],'object_index':5,'serial_number':6,
            'client_started':True,'client_ended':False,'layout_code_validated':True}
        self.attempt=GatherHudAttempt(7,(1,99,0),self.report,self.idle,observed_at=10,now=10)
        self.attempt.submitted(10)

    def observe(self,time,progress=None,actions=None,**changes):
        report={**self.report,'actions':[self.action] if actions is None else actions,**changes}
        return self.attempt.observe(report,progress or self.active,observed_at=time,now=time)

    def test_success_requires_owned_progress_then_end_without_claiming_item(self):
        self.assertEqual(self.observe(11),'waiting')
        success=replace(self.active,finalizing=True,success_animation_playing=True)
        self.assertEqual(self.observe(12,success),'waiting')
        self.assertEqual(self.observe(13,self.idle,[]),'hud_success')
        self.assertFalse(self.attempt.item_receipt_confirmed)

    def test_previous_final_animation_cannot_confirm_new_attempt(self):
        old=replace(self.active,finalizing=True,success_animation_playing=True)
        self.assertEqual(self.observe(11,old),'unconfirmed')

    def test_failure_is_terminal(self):
        self.observe(11)
        failed=replace(self.active,finalizing=True,failure_animation_playing=True)
        self.assertEqual(self.observe(12,failed),'hud_failure')
        self.assertEqual(self.observe(13),'hud_failure')

    def test_other_player_or_action_is_rejected(self):
        self.assertEqual(self.observe(11,player_identity=[8,9]),'unconfirmed')

    def test_disappearing_hud_without_result_is_unconfirmed(self):
        self.observe(11)
        self.assertEqual(self.observe(12,self.idle,[]),'unconfirmed')

    def test_old_samples_cannot_extend_deadline(self):
        self.assertEqual(self.attempt.observe(self.report,self.idle,observed_at=10,now=24),'waiting')
        self.assertEqual(self.attempt.observe(self.report,self.idle,observed_at=10,now=25),'unconfirmed')

    def test_replacement_after_success_animation_is_rejected(self):
        self.observe(11)
        self.observe(12,replace(self.active,finalizing=True,success_animation_playing=True))
        replacement={**self.action,'serial_number':99}
        self.assertEqual(self.observe(13,actions=[replacement]),'unconfirmed')

    def test_busy_baseline_and_duplicate_submission_are_rejected(self):
        with self.assertRaises(ValueError):
            GatherHudAttempt(7,(1,99,0),{**self.report,'actions':[self.action]},self.idle,observed_at=10,now=10)
        with self.assertRaises(ValueError):self.attempt.submitted(10)

    def test_missing_player_cannot_inherit_cached_hud_success(self):
        self.observe(11)
        self.observe(12,replace(self.active,finalizing=True,success_animation_playing=True))
        self.assertEqual(self.observe(13,replace(self.idle,stage='player_absent'),[]),'unconfirmed')

    def test_restarted_hud_cannot_inherit_cached_success(self):
        self.observe(11)
        self.observe(12,replace(self.active,finalizing=True,success_animation_playing=True))
        self.assertEqual(self.observe(13,self.active,[]),'unconfirmed')

    def test_delivery_ack_uses_actual_dispatch_time_without_relabeling_baseline(self):
        attempt=GatherHudAttempt(7,(1,99,0),self.report,self.idle,observed_at=10,now=10.7)
        attempt.submitted(11.2,dispatched_at=10.7)
        self.assertEqual(attempt.last_observed_at,10)
        self.assertEqual(attempt.submitted_at,11.2)

    def test_stale_at_dispatch_or_excessive_ack_delay_remain_rejected(self):
        for dispatched,ack in ((11.1,11.2),(10.5,12)):
            attempt=GatherHudAttempt(7,(1,99,0),self.report,self.idle,observed_at=10,now=10)
            with self.subTest(dispatched=dispatched),self.assertRaises(ValueError):
                attempt.submitted(ack,dispatched_at=dispatched)
