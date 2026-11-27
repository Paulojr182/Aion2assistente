import unittest
from unittest.mock import patch
from aion.action_bindings import observe_action_bindings
from aion.reflection_fields import ReflectionError


class AxisDiagnosticScopeTests(unittest.TestCase):
    def test_axis_binding_is_accepted_in_normal_observation_only_after_authorized_review(self):
        # Axis delivery was authorized by the user on 08/11; code is still checked against axis_* fingerprints.
        with patch('aion.action_bindings.observe_player',return_value={'player_present':False,'stage':'absent'}) as observe:
            report=observe_action_bindings(None,{},[],action_name='Move_Forward')
        observe.assert_called_once()
        self.assertEqual(report['bindings'],[])

    def test_unreviewed_action_names_are_still_rejected(self):
        with patch('aion.action_bindings.observe_player') as observe:
            for name in ('Move_Back','Move_Left','Jump','ClientCheatFly'):
                with self.subTest(name=name),self.assertRaises(ReflectionError):observe_action_bindings(None,{},[],action_name=name)
        observe.assert_not_called()

    def test_read_only_diagnostic_does_not_grant_dispatch_approval(self):
        with patch('aion.action_bindings.observe_player',return_value={'player_present':False,'stage':'absent'}):
            report=observe_action_bindings(None,{},[],action_name='Move_Forward',diagnostic_only=True)
        self.assertFalse(report['game_actions_executed'])
        self.assertFalse(report['background_dispatch_validated'])
        self.assertEqual(report['bindings'],[])
