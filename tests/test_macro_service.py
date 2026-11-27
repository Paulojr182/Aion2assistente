import threading,time,unittest
from unittest.mock import patch
from aion.macro_service import MacroService
from aion.macro_loop import MacroSnapshot,MacroTarget,SnapshotUnavailable


class SimulatedEnemies:
    def __init__(self):
        self.health=[2,2];self.selected=-1;self.active=False;self.history=[];self.finished=threading.Event();self.closed=False
    def snapshot(self):
        target=None
        if self.selected<len(self.health) and self.selected>=0:
            if self.active:self.health[self.selected]=max(0,self.health[self.selected]-1)
            target=MacroTarget((self.selected+10,100),self.health[self.selected],2,True)
        return MacroSnapshot('owned-simulation',time.monotonic(),100,100,self.active,target)
    def stop_macro(self,*,force=False):self.active=False;self.history.append('stop')
    def ensure_macro(self,snapshot):self.active=True;self.history.append('combo');return True
    def next_target(self,snapshot):
        if self.active:raise AssertionError('Combo must stop before selecting another enemy')
        self.selected+=1;self.history.append('next')
        if self.selected>=len(self.health):self.finished.set()
    def close(self):self.active=False;self.closed=True


class MacroServiceTests(unittest.TestCase):
    def setUp(self):
        # nao depende do data/profile.json real do usuario (estilo de ataque, raio, alvos)
        import aion.macro_service as ms
        defaults={'center':None,'radius':None,'flight_min_stamina':0.70,'combo':(),'combat_names':[],'gather_names':[],
                  'combat_exclude':False,'gather_exclude':False}
        patcher=patch.object(ms,'_parse_options',return_value=defaults);patcher.start();self.addCleanup(patcher.stop)
    def test_stop_then_start_during_read_cancels_old_request_without_losing_new_one(self):
        entered=threading.Event();release=threading.Event();resumed=threading.Event();instances=[]
        class Adapter:
            confirmation='hud';last_collection_result=None
            def __init__(self,policy,*args,**kwargs):
                self.policy=policy;self.cancelled=kwargs['cancelled'];self.first=not instances
                self.sent_old=False;instances.append(self)
            def tick(self,now):
                if self.first:
                    entered.set();release.wait(1)
                    self.sent_old=not self.cancelled()
                    self.policy.stop()
                else:
                    self.policy.status='Aguardando recursos';resumed.set()
        backend=SimulatedEnemies()
        with patch('aion.macro_service.ActivityAdapter',Adapter):
            service=MacroService(lambda progress:backend,interval=0.01)
            service.launch();service.start('gathering')
            try:
                self.assertTrue(entered.wait(1))
                service.stop();service.start('gathering');release.set()
                self.assertTrue(resumed.wait(1))
                self.assertFalse(instances[0].sent_old)
                self.assertTrue(service.get_status()['requested_running'])
                self.assertEqual(len(instances),2)
            finally:
                release.set();self.assertTrue(service.shutdown())

    def test_explicit_restart_after_activity_failure_creates_fresh_policy(self):
        failed=threading.Event();resumed=threading.Event();instances=[]
        class Adapter:
            confirmation='hud';last_collection_result=None
            def __init__(self,policy,*args,**kwargs):
                self.policy=policy;self.first=not instances;instances.append(self)
            def tick(self,now):
                if self.first:
                    self.policy.running=False;self.policy.status='Falha confirmada';failed.set()
                else:
                    self.policy.status='Aguardando recursos';resumed.set()
        backend=SimulatedEnemies()
        with patch('aion.macro_service.ActivityAdapter',Adapter):
            service=MacroService(lambda progress:backend,interval=0.01)
            service.launch();service.start('gathering')
            try:
                self.assertTrue(failed.wait(1))
                deadline=time.monotonic()+1
                while service.desired.is_set() and time.monotonic()<deadline:time.sleep(0.005)
                self.assertFalse(service.desired.is_set())
                service.start('gathering')
                self.assertTrue(resumed.wait(1))
                self.assertIsNot(instances[0].policy,instances[1].policy)
                self.assertTrue(service.get_status()['requested_running'])
            finally:self.assertTrue(service.shutdown())

    def test_failed_activity_stays_stopped_without_automatic_retry(self):
        backend=SimulatedEnemies()
        failed=threading.Event()
        class FailedAdapter:
            confirmation='hud';last_collection_result=None
            calls=0
            def __init__(self,policy,*args,**kwargs):self.policy=policy
            def tick(self,now):
                type(self).calls+=1
                self.policy.running=False
                self.policy.status='Ação não confirmada'
                failed.set()
        with patch('aion.macro_service.ActivityAdapter',FailedAdapter):
            service=MacroService(lambda progress:backend,interval=0.01)
            service.launch();service.start('gathering')
            try:
                self.assertTrue(failed.wait(1))
                deadline=time.monotonic()+1
                while service.desired.is_set() and time.monotonic()<deadline:time.sleep(0.005)
                self.assertFalse(service.desired.is_set())
                time.sleep(0.1)
                self.assertEqual(FailedAdapter.calls,1)
                self.assertFalse(service.get_status()['running'])
                self.assertEqual(service.get_status()['message'],'Ação não confirmada')
            finally:self.assertTrue(service.shutdown())

    def test_two_enemy_deaths_in_background_advance_target_and_shutdown_stops(self):
        backend=SimulatedEnemies()
        service=MacroService(lambda progress:backend,interval=0.01,foreground=lambda: False)
        service.launch();service.start()
        try:
            self.assertTrue(backend.finished.wait(3),'Simulation did not advance through both enemies')
            self.assertIs(service.get_status()['window_foreground'], False)
            self.assertEqual(backend.health,[0,0])
            self.assertEqual(backend.history.count('next'),3)
            self.assertGreaterEqual(backend.history.count('combo'),4)
            deadline=time.monotonic()+1
            while service.get_status().get('defeated_total',0)<2 and time.monotonic()<deadline:time.sleep(0.005)
            self.assertEqual(service.get_status()['defeated_total'],2)
            self.assertGreaterEqual(service.get_status()['damage_events'],2)
        finally:self.assertTrue(service.shutdown())
        self.assertTrue(backend.closed);self.assertFalse(backend.active)
    def test_stop_during_connection_cannot_start_after_initialization(self):
        gate=threading.Event();backend=SimulatedEnemies()
        def factory(progress):gate.wait(1);return backend
        service=MacroService(factory,interval=0.01);service.launch();service.start();service.stop();gate.set()
        try:
            deadline=time.monotonic()+1
            while not service.get_status()['connected'] and time.monotonic()<deadline:time.sleep(0.01)
            self.assertTrue(service.get_status()['connected'])
            self.assertNotIn('combo',backend.history);self.assertNotIn('next',backend.history)
        finally:service.shutdown()

    def test_temporary_snapshot_failure_pauses_then_resumes_combat(self):
        class UnstableEnemies(SimulatedEnemies):
            failed=False
            def snapshot(self):
                if self.active and not self.failed:
                    self.failed=True
                    raise SnapshotUnavailable('Scene changed')
                return super().snapshot()
        backend=UnstableEnemies()
        service=MacroService(lambda progress:backend,interval=0.01)
        service.launch()
        service.start()
        try:
            self.assertTrue(backend.finished.wait(3))
            self.assertTrue(backend.failed)
            self.assertEqual(backend.health,[0,0])
            self.assertNotEqual(service.get_status()['state'],'error')
        finally:
            self.assertTrue(service.shutdown())
