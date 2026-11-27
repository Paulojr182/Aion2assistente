import unittest
from dataclasses import replace
from aion.macro_loop import MacroLoop,MacroSnapshot,MacroTarget
from aion.macro_loop import TargetChanged,MacroNotReady


class Backend:
    def __init__(self):self.calls=[];self.accept=True
    def stop_macro(self,*,force=False):self.calls.append(('stop',force))
    def next_target(self,snapshot):self.calls.append(('next',))
    def ensure_macro(self,snapshot):self.calls.append(('macro',snapshot.target.identity));return self.accept


class MacroLoopTests(unittest.TestCase):
    def snapshot(self,**changes):
        return replace(MacroSnapshot('session:player',10,100,100,False,MacroTarget((10,20),200,200,True)),**changes)
    def test_dead_enemy_stops_before_searching_next(self):
        backend=Backend();loop=MacroLoop(backend)
        loop.step(self.snapshot(),running=True,now=10)
        backend.calls.clear()
        state=loop.step(self.snapshot(captured_at=10.2,target=MacroTarget((10,20),0,200,True)),running=True,now=10.2)
        self.assertEqual(state['state'],'searching')
        self.assertEqual(backend.calls,[('stop',True),('next',)])
    def test_same_living_target_keeps_macro_without_restarting(self):
        backend=Backend();loop=MacroLoop(backend)
        loop.step(self.snapshot(),running=True,now=10);backend.calls.clear()
        loop.step(self.snapshot(captured_at=10.2),running=True,now=10.2)
        self.assertEqual(backend.calls,[('macro',(10,20))])
    def test_non_enemy_is_never_attacked(self):
        backend=Backend();loop=MacroLoop(backend)
        loop.step(self.snapshot(target=MacroTarget((10,20),200,200,False)),running=True,now=10)
        self.assertNotIn(('macro',(10,20)),backend.calls)
        self.assertEqual(backend.calls[-1],('next',))
    def test_no_target_search_is_rate_limited(self):
        backend=Backend();loop=MacroLoop(backend)
        loop.step(self.snapshot(target=None),running=True,now=10)
        loop.step(self.snapshot(captured_at=10.2,target=None),running=True,now=10.2)
        self.assertEqual(backend.calls.count(('next',)),1)
    def test_player_death_stops_without_search(self):
        backend=Backend();loop=MacroLoop(backend)
        state=loop.step(self.snapshot(player_health=0),running=True,now=10)
        self.assertEqual(state['state'],'waiting');self.assertTrue(all(call[0]=='stop' for call in backend.calls))
    def test_stale_snapshot_stops_and_rejects_attack(self):
        backend=Backend();loop=MacroLoop(backend)
        with self.assertRaises(RuntimeError):loop.step(self.snapshot(),running=True,now=11)
        self.assertEqual(backend.calls,[('stop',True)])
    def test_target_replacement_stops_before_new_macro(self):
        backend=Backend();loop=MacroLoop(backend)
        loop.step(self.snapshot(),running=True,now=10);backend.calls.clear()
        loop.step(self.snapshot(captured_at=10.2,target=MacroTarget((11,21),100,100,True)),running=True,now=10.2)
        self.assertEqual(backend.calls,[('stop',True),('macro',(11,21))])
    def test_idle_preview_does_not_force_stop_manual_macro(self):
        backend=Backend();loop=MacroLoop(backend)
        loop.step(self.snapshot(macro_active=True),running=False,now=10)
        self.assertEqual(backend.calls,[('stop',False)])
    def test_user_stop_releases_running_macro(self):
        backend=Backend();loop=MacroLoop(backend)
        loop.step(self.snapshot(),running=True,now=10);backend.calls.clear()
        loop.step(self.snapshot(captured_at=10.2),running=False,now=10.2)
        self.assertEqual(backend.calls,[('stop',True)])
    def test_unconfirmed_activation_is_not_reported_as_attack(self):
        backend=Backend();backend.accept=False;loop=MacroLoop(backend)
        with self.assertRaises(RuntimeError):loop.step(self.snapshot(),running=True,now=10)
    def test_enemy_dying_at_activation_retries_instead_of_stopping_service(self):
        backend=Backend();loop=MacroLoop(backend)
        def changed(snapshot):raise TargetChanged('enemy died')
        backend.ensure_macro=changed
        state=loop.step(self.snapshot(),running=True,now=10)
        self.assertEqual(state['state'],'searching');self.assertEqual(loop.target,(10,20))
    def test_game_denied_macro_is_retried_without_spamming(self):
        backend=Backend();loop=MacroLoop(backend);attempts=[]
        def unavailable(snapshot):attempts.append(1);raise MacroNotReady('cooldown')
        backend.ensure_macro=unavailable
        self.assertEqual(loop.step(self.snapshot(),running=True,now=10)['state'],'waiting')
        loop.step(self.snapshot(captured_at=10.2),running=True,now=10.2)
        self.assertEqual(len(attempts),1)
        loop.step(self.snapshot(captured_at=11.1),running=True,now=11.1)
        self.assertEqual(len(attempts),2)

    def test_missing_target_does_not_cycle_if_it_returns(self):
        backend=Backend()
        loop=MacroLoop(backend)
        loop.step(self.snapshot(),running=True,now=10)
        state=loop.step(self.snapshot(captured_at=10.2,target=None),running=True,now=10.2)
        self.assertEqual(state['state'],'waiting')
        self.assertNotIn(('next',),backend.calls)
        state=loop.step(self.snapshot(captured_at=10.4),running=True,now=10.4)
        self.assertEqual(state['state'],'attacking')
        self.assertNotIn(('next',),backend.calls)
