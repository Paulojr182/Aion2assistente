import unittest
from dataclasses import replace
from aion.core import Observation,Entity,CombatPolicy,Command
from aion.provider import ProviderCapabilities,IntegrationUnavailable
from aion.combat_runner import CombatRunner,StopUnconfirmed


class FakeProvider:
    def __init__(self):
        self.caps=ProviderCapabilities(True,True,True,True,True)
        self.state=False;self.commands=[];self.closed=0
        self.obs=Observation('test-session',10,(Entity(1,11,'Monster',5,100),),(1,11))
        self.fail_observe=False;self.fail_toggle_after_delivery=False;self.state_unknown=False

    def capabilities(self):return self.caps
    def macro_state(self,*,session):return None if self.state_unknown else self.state
    def observe(self):
        if self.fail_observe:raise OSError('reader disconnected')
        return self.obs
    def execute(self,command,*,session,macro_key,expected_target):
        self.commands.append((command,session,macro_key,expected_target))
        if command.operation=='set_macro':
            self.state=command.argument
            if self.fail_toggle_after_delivery:
                self.fail_toggle_after_delivery=False
                raise OSError('delivery uncertain')
        elif command.operation=='select_target':self.obs=replace(self.obs,selected=command.argument)
        return True
    def close(self):self.closed+=1


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.provider=FakeProvider();self.runner=CombatRunner(self.provider,clock=lambda:10.2)

    def test_no_commands_before_start(self):
        self.assertIsNone(self.runner.tick());self.assertEqual(self.provider.commands,[])

    def test_background_observation_requires_explicit_transport_capability(self):
        self.provider.obs=replace(self.provider.obs,foreground=False,background_input_ready=True)
        self.runner.start();self.assertIsNone(self.runner.tick())
        self.assertEqual(self.provider.commands,[])
        self.assertIn('segundo plano',self.runner.last_error)

    def test_background_capability_and_readiness_allow_internal_command(self):
        self.provider.caps=replace(self.provider.caps,background_commands=True)
        self.provider.obs=replace(self.provider.obs,foreground=False,background_input_ready=True)
        self.runner.start();self.assertEqual(self.runner.tick(),Command('set_macro',True))

    def test_background_capability_alone_does_not_allow_command(self):
        self.provider.caps=replace(self.provider.caps,background_commands=True)
        self.provider.obs=replace(self.provider.obs,foreground=False)
        self.runner.start();self.assertIsNone(self.runner.tick());self.assertEqual(self.provider.commands,[])

    def test_missing_live_capabilities_prevent_start(self):
        self.provider.caps=ProviderCapabilities(observation=True)
        with self.assertRaises(IntegrationUnavailable):self.runner.start()
        self.assertEqual(self.provider.commands,[])

    def test_unknown_initial_macro_state_prevents_toggle(self):
        self.provider.state_unknown=True
        with self.assertRaises(IntegrationUnavailable):self.runner.start()
        self.assertEqual(self.provider.commands,[])

    def test_active_initial_macro_is_not_toggled_blindly(self):
        self.provider.state=True
        with self.assertRaises(IntegrationUnavailable):self.runner.start()
        self.assertTrue(self.provider.state)

    def test_continuous_macro_activated_only_once(self):
        self.runner.start()
        for _ in range(20):self.runner.tick()
        self.assertEqual([r[0] for r in self.provider.commands],[Command('set_macro',True)])
        self.assertEqual(self.provider.commands[0][1:],('test-session','ç',(1,11)))

    def test_selection_precedes_macro_activation(self):
        self.provider.obs=replace(self.provider.obs,selected=None)
        self.runner.start();self.runner.tick();self.runner.tick()
        self.assertEqual([r[0] for r in self.provider.commands],
                         [Command('select_target',(1,11)),Command('set_macro',True)])

    def test_uncertain_delivery_is_verified_before_next_toggle(self):
        self.runner.start();self.provider.fail_toggle_after_delivery=True
        self.runner.tick()
        self.assertEqual(self.runner.policy.pending,Command('verify_macro_state'))
        self.provider.state_unknown=True;self.runner.tick()
        self.assertEqual(len(self.provider.commands),1)
        self.provider.state_unknown=False;self.runner.tick()
        self.assertEqual([r[0] for r in self.provider.commands],
                         [Command('set_macro',True),Command('set_macro',False)])
        self.assertTrue(self.runner.quiescent)

    def test_close_waits_for_focus_and_acknowledged_stop(self):
        self.runner.start();self.runner.tick()
        self.provider.obs=replace(self.provider.obs,foreground=False)
        with self.assertRaises(StopUnconfirmed):self.runner.close()
        self.assertEqual(self.provider.closed,0)
        self.assertTrue(self.provider.state)
        self.provider.obs=replace(self.provider.obs,foreground=True)
        self.runner.tick();self.runner.close();self.runner.close()
        self.assertFalse(self.provider.state);self.assertEqual(self.provider.closed,1)

    def test_reader_failure_does_not_falsely_confirm_macro_stop(self):
        self.runner.start();self.runner.tick();self.provider.fail_observe=True
        self.runner.tick()
        self.assertTrue(self.runner.policy.macro_on)
        self.assertFalse(self.runner.policy.running)
        self.provider.fail_observe=False;self.runner.tick()
        self.assertFalse(self.runner.policy.macro_on)

    def test_new_session_never_receives_old_session_stop(self):
        self.runner.start();self.runner.tick()
        self.provider.obs=replace(self.provider.obs,session='other-session')
        self.runner.tick()
        self.assertEqual(len(self.provider.commands),1)
        self.assertFalse(self.runner.quiescent)
