import unittest
from dataclasses import replace
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from pathlib import Path
from aion.core import CombatPolicy, Entity, Observation, Mode, Skill, Command
from aion.profiles import Profiles, DEFAULT


class CombatTests(unittest.TestCase):
    def setUp(self):
        self.entity = Entity(12, 24, 'Boss', 8, 100, kind='boss')
        self.obs = Observation('session-1', 10, (self.entity,), (12, 24))
        self.policy = CombatPolicy()
        self.policy.start()

    def activate(self):
        command = self.policy.step(self.obs, 10)
        self.assertEqual(command, Command('set_macro', True))
        self.policy.acknowledge(command, True, 10)

    def test_continuous_macro_is_not_repeated(self):
        self.activate()
        self.assertIsNone(self.policy.step(self.obs, 10.2))
        self.assertTrue(self.policy.macro_on)

    def test_acquire_nearest_then_wait_for_confirmed_target(self):
        near = replace(self.entity, id=2, actor=4, distance=2)
        obs = replace(self.obs, selected=None, entities=(self.entity, near))
        command = self.policy.step(obs, 10)
        self.assertEqual(command, Command('select_target', (2, 4)))
        self.assertIsNone(self.policy.step(obs, 10.1))
        self.policy.acknowledge(command, True, 10.1)
        self.assertIsNone(self.policy.step(obs, 10.2))
        self.assertFalse(self.policy.macro_on)
        self.assertEqual(self.policy.step(replace(obs, selected=(2, 4)), 10.3), Command('set_macro', True))

    def test_no_attack_on_player_hidden_dead_or_friendly(self):
        for entity in (replace(self.entity, hp=0), replace(self.entity, hidden=True),
                       replace(self.entity, hostile=False), replace(self.entity, kind='player')):
            self.assertIsNone(self.policy.step(replace(self.obs, entities=(entity,)), 10))

    def test_actor_reuse_requires_new_selection(self):
        command = self.policy.step(replace(self.obs, entities=(replace(self.entity, actor=99),)), 10)
        self.assertEqual(command, Command('select_target', (12, 99)))

    def test_macro_off_before_switching_dead_target(self):
        self.activate()
        command = self.policy.step(replace(self.obs, entities=(replace(self.entity, hp=0),)), 10.2)
        self.assertEqual(command, Command('set_macro', False))

    def test_semi_manual_does_not_acquire_targets(self):
        policy = CombatPolicy(Mode.SEMI_MANUAL)
        policy.start()
        self.assertIsNone(policy.step(replace(self.obs, selected=None), 10))

    def test_stale_or_unfocused_data_cannot_start_macro(self):
        for obs in (replace(self.obs, observed_at=0), replace(self.obs, foreground=False),
                    replace(self.obs, connected=False)):
            self.assertIsNone(self.policy.step(obs, 10))

    def test_verified_background_transport_does_not_require_foreground(self):
        obs=replace(self.obs,foreground=False,background_input_ready=True)
        self.assertEqual(self.policy.step(obs,10),Command('set_macro',True))

    def test_background_readiness_does_not_allow_stale_data(self):
        obs=replace(self.obs,foreground=False,background_input_ready=True,observed_at=0)
        self.assertIsNone(self.policy.step(obs,10))

    def test_background_stop_can_be_confirmed_without_stealing_focus(self):
        self.activate();self.policy.stop()
        obs=replace(self.obs,foreground=False,background_input_ready=True)
        self.assertEqual(self.policy.step(obs,10.2),Command('set_macro',False))

    def test_stop_remembers_macro_until_acknowledged(self):
        self.activate()
        self.policy.stop()
        command = self.policy.step(self.obs, 10.2)
        self.assertTrue(self.policy.macro_on)
        self.policy.acknowledge(command, True, 10.2)
        self.assertFalse(self.policy.macro_on)

    def test_unfocused_stop_waits_without_claiming_macro_is_off(self):
        self.activate()
        self.policy.stop()
        self.assertIsNone(self.policy.step(replace(self.obs, foreground=False), 10.2))
        self.assertTrue(self.policy.macro_on)
        self.assertEqual(self.policy.step(self.obs, 10.3), Command('set_macro', False))

    def test_uncertain_toggle_requires_explicit_verification(self):
        command = self.policy.step(self.obs, 10)
        self.policy.acknowledge(command, False, 10)
        self.assertEqual(self.policy.pending, Command('verify_macro_state'))
        self.assertIsNone(self.policy.step(self.obs, 10.1))
        self.policy.confirm_macro_state(True)
        self.assertEqual(self.policy.step(self.obs, 10.2), Command('set_macro', False))

    def test_session_change_never_toggles_new_game(self):
        self.activate()
        self.assertIsNone(self.policy.step(replace(self.obs, session='new-session'), 10.2))
        self.assertFalse(self.policy.running)
        self.assertTrue(self.policy.macro_on)

    def test_skills_require_observed_availability_range_and_cooldown(self):
        self.policy = CombatPolicy(skills=(Skill('1', 2, 10),))
        self.policy.start()
        self.activate()
        self.assertIsNone(self.policy.step(self.obs, 10.1))
        obs = replace(self.obs, ready_skills=frozenset({'1'}))
        command = self.policy.step(obs, 10.1)
        self.assertEqual(command, Command('cast', '1'))
        self.policy.acknowledge(command, True, 10.1)
        self.assertIsNone(self.policy.step(obs, 10.3))
        self.assertEqual(self.policy.step(replace(obs, observed_at=12.2), 12.2), Command('cast', '1'))

    def test_no_cast_while_casting_or_without_mana(self):
        self.policy = CombatPolicy(skills=(Skill('1', 0, 10),))
        self.policy.start()
        self.activate()
        for change in ({'casting': True}, {'mana_sufficient': False}):
            self.assertIsNone(self.policy.step(replace(self.obs, ready_skills=frozenset({'1'}), **change), 10.2))

    def test_selection_retry_limit_stops_without_toggling_macro(self):
        for now in (10, 12, 14):
            obs = replace(self.obs, selected=None, observed_at=now)
            command = self.policy.step(obs, now)
            self.assertEqual(command.operation, 'select_target')
            self.policy.acknowledge(command, True, now)
        self.assertIsNone(self.policy.step(replace(obs, observed_at=16), 16))
        self.assertFalse(self.policy.running)


class ProfileTests(unittest.TestCase):
    def test_preferences_round_trip_without_touching_original(self):
        with TemporaryDirectory() as folder:
            profiles = Profiles(folder)
            data = profiles.load()
            data['macro_key'] = 'ç'
            profiles.save(data)
            self.assertEqual(profiles.load(), data)

    def test_invalid_profile_is_preserved(self):
        with TemporaryDirectory() as folder:
            profiles = Profiles(folder)
            profiles.path.write_text('{bad', encoding='utf-8')
            with self.assertRaises(ValueError):
                profiles.load()
            self.assertEqual(profiles.path.read_text(encoding='utf-8'), '{bad')


if __name__ == '__main__':
    unittest.main()
