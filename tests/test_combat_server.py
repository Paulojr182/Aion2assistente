import json,os,tempfile,threading,time,unittest,uuid
from pathlib import Path
from unittest.mock import Mock, patch
from combat_server import serve
from aion.combat_protocol import request
from aion.macro_loop import MacroSnapshot, MacroTarget
from aion.macro_service import MacroService
from aion.visual_odyle_route import defend_with_automatic_attack


@unittest.skipUnless(os.name=='nt','Windows current-user IPC')
class CombatServerTests(unittest.TestCase):
    def test_visual_defense_reconciles_corrupted_ocr_with_selected_native_target(self):
        backend, loop = Mock(), Mock()
        loop.was_running = False
        loop.step.return_value = {'state': 'attacking', 'message': 'Atacando'}
        service = MacroService(lambda progress: backend)
        service.update(connected=True)
        service.start_defense('targpatiiihre89ano', visual=True)
        generation = service.request_generation

        other = MacroTarget((13, 20), 500, 500, True, 'Aranha de Od do Pântano (Nv. 14)')
        service._defense_step(backend, loop, MacroSnapshot('scope', time.monotonic(), 900, 1000, False, other),
                              generation, True, 1)
        loop.step.assert_not_called()

        targon = MacroTarget((12, 40), 500, 500, True, 'Targon do Pântano (Nv. 14)')
        selected = MacroSnapshot('scope', time.monotonic(), 900, 1000, False, targon)
        with patch('aion.macro_service._parse_options', return_value={'combo': ((1, .25),)}):
            service._defense_step(backend, loop, selected, generation, True, 1)
        self.assertEqual(loop.step.call_args.args, (selected,))
        self.assertEqual(service.defense_identity, ('scope', targon.identity))

    def test_defense_selects_missing_target_before_starting_configured_macro(self):
        backend, loop = Mock(), Mock()
        loop.was_running = False
        loop.step.return_value = {'state': 'attacking', 'message': 'Atacando'}
        service = MacroService(lambda progress: backend)
        service.update(connected=True)
        service.start_defense('targon do pantano')
        generation = service.request_generation
        missing = MacroSnapshot('scope', time.monotonic(), 900, 1000, False, None)
        service._defense_step(backend, loop, missing, generation, True, 1)
        backend.next_target.assert_called_once_with(missing)
        loop.step.assert_not_called()

        wrong = MacroTarget((13, 20), 500, 500, True, 'Aranha de Od do Pântano')
        service._defense_step(backend, loop, MacroSnapshot('scope', time.monotonic(), 900, 1000, False, wrong),
                              generation, True, 1)
        loop.step.assert_not_called()

        targon = MacroTarget((12, 40), 500, 500, True, 'Targon do Pântano (Nv. 45)')
        selected = MacroSnapshot('scope', time.monotonic(), 900, 1000, False, targon)
        with patch('aion.macro_service._parse_options', return_value={'combo': ((1, .25),)}):
            service._defense_step(backend, loop, selected, generation, True, 1)
        self.assertEqual(loop.step.call_args.args, (selected,))
        self.assertTrue(loop.step.call_args.kwargs['running'])
        self.assertEqual(service.defense_identity, ('scope', targon.identity))

    def test_defense_uses_the_macro_on_one_identity_then_releases_it(self):
        class Backend:
            def __init__(self):
                self.reader = self
                self.attacked = []
                self.searches = 0
                self.samples = 0
                self.health = 900
                self.active = False

            def flight_state(self):
                return {'movement': {'MovementMode': 1}, 'player_identity': [98, 10]}

            def snapshot(self):
                self.samples += 1
                first = MacroTarget((12, 40), 500, 500, True, 'Targon do Pântano (Nv. 45)')
                other = MacroTarget((13, 20), 500, 500, True, first.label)
                target = other if self.attacked else first
                return MacroSnapshot('scope', time.monotonic(), self.health, 1000, self.active, target,
                                     (first.identity,) if self.attacked else (), player_identity=(98, 10))

            def stop_macro(self, *, force=False):
                self.active = False

            def next_target(self, snapshot):
                self.searches += 1

            def ensure_macro(self, snapshot):
                self.active = True
                self.attacked.append(snapshot.target.identity)
                return True

            def close(self):
                pass

        backend = Backend()
        token = uuid.uuid4().hex
        name = 'AionRebuildCombat-' + token
        with tempfile.TemporaryDirectory() as directory:
            worker = threading.Thread(target=serve, args=(directory, 123, 456, token, lambda progress: backend),
                                      daemon=True)
            with patch('aion.macro_service._parse_options', return_value={
                'combo': (), 'combat_names': [], 'radius': None,
            }):
                worker.start()
                try:
                    until = time.monotonic() + 3
                    while time.monotonic() < until:
                        try:
                            if request(name, 'status')['connected']:
                                break
                        except OSError:
                            pass
                        time.sleep(.02)
                    else:
                        self.fail('Combat worker did not connect.')
                    request(name, 'watch_defense')
                    baseline = backend.samples
                    until = time.monotonic() + 2
                    while backend.samples < baseline + 2 and time.monotonic() < until:
                        time.sleep(.02)
                    self.assertGreaterEqual(backend.samples, baseline + 2)
                    backend.health -= 1
                    until = time.monotonic() + 2
                    while time.monotonic() < until:
                        candidate = request(name, 'watch_defense').get('defense_candidate')
                        if candidate:
                            break
                        time.sleep(.02)
                    else:
                        self.fail('The one-point hit was not detected.')
                    self.assertEqual(candidate['target'], [12, 40])
                    defend_with_automatic_attack('targon do pantano', lambda task, **kw: request(name, task, **kw),
                                                 target=candidate['target'],
                                                 cancelled=lambda: False, report=lambda message: None)
                    self.assertEqual(backend.attacked, [(12, 40)])
                    self.assertEqual(backend.searches, 0)
                    self.assertFalse(backend.active)
                finally:
                    request(name, 'shutdown')
                    worker.join(2)
        self.assertFalse(worker.is_alive())

    def test_ui_commands_reach_owned_worker_without_game(self):
        class Backend:
            def __init__(self):self.closed=False
            def snapshot(self):return MacroSnapshot('test-owned',time.monotonic(),100,100,False,None)
            def stop_macro(self,*,force=False):return True
            def next_target(self,snapshot):return True
            def ensure_macro(self,snapshot):raise AssertionError('No target may be attacked')
            def close(self):self.closed=True
        backend=Backend();token=uuid.uuid4().hex;errors=[]
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)
            def server():
                try:serve(base,123,456,token,lambda progress:backend, foreground=lambda: False)
                except Exception as exc:errors.append(exc)
            worker=threading.Thread(target=server,daemon=True);worker.start()
            name='AionRebuildCombat-'+token
            try:
                deadline=time.monotonic()+2
                while not (base/'data/combat_session.json').exists() and not errors and time.monotonic()<deadline:time.sleep(0.01)
                self.assertEqual(errors,[])
                metadata=json.loads((base/'data/combat_session.json').read_text('utf-8'))
                self.assertEqual(metadata['token'],token)
                request(name,'start')
                deadline=time.monotonic()+2
                while time.monotonic()<deadline:
                    status=request(name,'status')
                    if status['running']:break
                    time.sleep(0.02)
                self.assertTrue(status['running'])
                self.assertIs(status['window_foreground'], False)
                scan_started = threading.Event()
                scan_release = threading.Event()

                def slow_scan(service, scope):
                    scan_started.set()
                    if not scan_release.wait(8):
                        raise RuntimeError('Scan was never released')
                    return {'monsters': [scope], 'gatherables': []}

                with patch.object(MacroService, 'scan_targets', slow_scan):
                    try:
                        self.assertEqual(request(name, 'scan_mobs'), {'pending': True})
                        self.assertTrue(scan_started.wait(1))
                        self.assertTrue(request(name, 'status')['connected'])
                        self.assertEqual(request(name, 'scan_mobs'), {'pending': True})
                        self.assertFalse(request(name, 'stop')['requested_running'])
                    finally:
                        scan_release.set()
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline:
                        scan = request(name, 'scan_mobs')
                        if not scan.get('pending'):
                            break
                        time.sleep(0.02)
                    self.assertEqual(scan, {'monsters': ['combat'], 'gatherables': []})
                deadline=time.monotonic()+2
                while time.monotonic()<deadline:
                    status=request(name,'status')
                    if not status['running']:break
                    time.sleep(0.02)
                self.assertFalse(status['running'])
                request(name,'shutdown');worker.join(2)
                self.assertFalse(worker.is_alive());self.assertEqual(errors,[]);self.assertTrue(backend.closed)
            finally:
                if worker.is_alive():
                    try:request(name,'shutdown')
                    except (OSError,ValueError,RuntimeError):pass
                    worker.join(2)
