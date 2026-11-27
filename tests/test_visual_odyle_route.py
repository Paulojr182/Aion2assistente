import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from aion.live_odyle_reader import ResourceNode, ResourceReadInterrupted
from aion.visual_flight import (
    OdyleUnavailable, ResourceArrivalUnconfirmed, StaminaRecoveryNeeded, approach_resource, collect_odyle,
)
from aion.visual_map_navigation import RouteMarkerUnconfirmed
from aion.visual_route_catalog import RoutePolicy
from aion.visual_odyle_route import (
    GatherDamageMonitor, GatherUnderAttack, collect_resource, defend_against, run_odyle_route, wait_after_damage,
)


class OdyleRouteTests(unittest.TestCase):
    def test_two_fresh_position_samples_confirm_arrival_without_reopening_the_map(self):
        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        image = SimpleNamespace(width=1920, height=1080)
        frames = [image] * 10
        nav.project_visible.side_effect = [None, (500, 400)]
        gauge.ratio.return_value = .8
        hud.route_flight_dialog.return_value = hud.moving.return_value = False
        now = 0

        def sleep(seconds):
            nonlocal now
            now += seconds

        def location():
            x = 800 if now < .8 else 100
            return (x, 20, 100), now

        approach_resource(nav, gauge, hud, press, Mock(), target=(10, 20), frame=Mock(side_effect=frames),
                          cancelled=lambda: False, sleep=sleep, clock=lambda: now, poll_interval=.25,
                          read_location=location)
        self.assertEqual([entry.args[0] for entry in press.call_args_list], [0x10, 0x29])
        nav.mark_visible_odyle.assert_called_once()
        self.assertLess(now, 1.5)

    def test_late_map_open_is_recognized_without_toggling_it_closed(self):
        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        image = SimpleNamespace(width=1920, height=1080)
        nav.project_visible.side_effect = (None, None, None, None, (960, 540))
        nav.route_glow.return_value = 60
        gauge.ratio.return_value = .8
        hud.map_panel_visible.return_value = False
        hud.route_flight_dialog.return_value = False

        approach_resource(nav, gauge, hud, press, Mock(), target=(10, 20), frame=lambda: image,
                          cancelled=lambda: False, sleep=lambda seconds: None, clock=lambda: 0)

        self.assertEqual([entry.args[0] for entry in press.call_args_list], [0x10, 0x29])
        nav.mark_visible_odyle.assert_not_called()

    def test_open_unaligned_map_leaves_controls_to_player(self):
        nav, gauge, hud, press, click = Mock(), Mock(), Mock(), Mock(), Mock()
        nav.project_visible.return_value = None
        hud.map_panel_visible.return_value = True

        with self.assertRaisesRegex(RuntimeError, 'O mapa abriu'):
            approach_resource(nav, gauge, hud, press, click, target=(10, 20), frame=Mock(),
                              cancelled=lambda: False, sleep=lambda seconds: None, clock=lambda: 0)

        press.assert_not_called()
        click.assert_not_called()
        nav.mark_visible_odyle.assert_not_called()

    def test_map_key_is_not_sent_over_matchmaking_prompt(self):
        nav, gauge, hud, press, click = Mock(), Mock(), Mock(), Mock(), Mock()
        nav.project_visible.return_value = None
        hud.map_blocker.return_value = 'O pareamento do AION 2 está aberto.'

        with self.assertRaisesRegex(RuntimeError, 'pareamento'):
            approach_resource(nav, gauge, hud, press, click, target=(10, 20), frame=Mock(),
                              cancelled=lambda: False, sleep=lambda seconds: None, clock=lambda: 0)

        press.assert_not_called()
        click.assert_not_called()

    def test_native_hit_interrupts_gathering_wait_and_lands_before_defense(self):
        nav, gauge, hud, visits, reader = Mock(), Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.return_value = .8
        gauge.airborne_ratio.return_value = None
        hud.player_health.return_value = None
        visits.resting.return_value = set()
        reader.resources.return_value = ([ResourceNode('Od', (10, 20, 100), 100, 130, 100, True)], ())
        events, status = [], {}
        now = 1.0

        def sleep(seconds):
            nonlocal now
            now += seconds
            if events == ['collect']:
                status.update(flight_motion=(5, now),
                              defense_candidate={'target': [12, 40], 'attacker': 'Targon do Pântano', 'observed_at': now})

        def collect(*args, wait_action, **kwargs):
            events.append('collect')
            if len(events) == 1:
                wait_action(1)
            return True

        def command(task, **kwargs):
            events.append(task)
            return {'defense_result': 'defeated'} if task == 'defend' else {'running': False}

        def land(*args, **kwargs):
            events.append('land')
            return True

        with patch('aion.visual_odyle_route.collect_odyle', side_effect=collect), \
                patch('aion.visual_odyle_route.finish_collection_landing', side_effect=land), \
                patch('aion.visual_odyle_route.time.monotonic', side_effect=lambda: now):
            run_odyle_route(nav, gauge, hud, visits, Mock(), Mock(), cancelled=lambda: visits.defer.called,
                            live_reader=reader, selected=('Od',), report=Mock(), combat_command=command,
                            defense_status=lambda: status, sleep=sleep)
        self.assertEqual(events, ['collect', 'land', 'defend', 'stop', 'collect'])

    def test_late_od_prompt_wins_over_a_missing_or_interrupted_live_read(self):
        for unavailable in (False, ResourceReadInterrupted('Leitura incompleta')):
            with self.subTest(unavailable=unavailable):
                nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
                nav.capture.return_value = SimpleNamespace(width=1920, height=1080), ()
                gauge.ratio.side_effect = [None, .8]
                gauge.airborne_ratio.return_value = .65
                hud.od_position.return_value = None
                hud.gather_action.return_value = False
                hud.gather_prompt.side_effect = [False, True, False]
                hud.odyle_receipts.side_effect = lambda frame: {'obteve od'} if press.called else set()
                verify = Mock(side_effect=[unavailable])
                now = 0

                def sleep(seconds):
                    nonlocal now
                    now += seconds

                self.assertTrue(collect_odyle(
                    nav, gauge, hud, press, Mock(), target=(10, 20), approach=False, airborne_charge=.65,
                    verify_live=verify, cancelled=lambda: False, sleep=sleep, clock=lambda: now,
                ))
                verify.assert_called_once_with((10, 20))
                self.assertEqual([call.args[0] for call in press.call_args_list], [0x09, 0x19])

    def test_offset_label_cannot_abort_ascent_or_move_character_sideways(self):
        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        frame = SimpleNamespace(width=1920, height=1080)
        nav.capture.return_value = frame, ()
        now = 0.0
        keys = []

        def sleep(seconds):
            nonlocal now
            now += seconds

        def send(key, **kwargs):
            keys.append(key)
            sleep(kwargs.get('duration', .12))

        def prompt(image):
            return keys == [0x15]

        press.side_effect = send
        gauge.ratio.side_effect = lambda image: .8 if 0x19 in keys else None
        gauge.airborne_ratio.side_effect = lambda image: None if 0x19 in keys else .65
        hud.od_position.return_value = (1280, 370)
        hud.gather_prompt.side_effect = prompt
        hud.gather_action.side_effect = prompt
        hud.odyle_receipts.side_effect = lambda image: {'obteve od'} if 0x09 in keys else set()

        self.assertTrue(collect_odyle(
            nav, gauge, hud, press, Mock(), target=(10, 20), approach=False, airborne_charge=.65,
            verify_live=lambda target: True, cancelled=lambda: False, sleep=sleep, clock=lambda: now,
            flight_policy=RoutePolicy(),
        ))
        self.assertEqual(keys, [0x15, 0x09, 0x19])

    def test_arrival_retries_the_same_map_opening_before_sending_more_keys(self):
        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        frames = [SimpleNamespace(name=name, width=1920, height=1080) for name in (
            'ground', 'map', 'map', 'ground', 'loading', 'arrival_map', 'ground',
        )]
        nav.project_visible.side_effect = lambda _, image: {'map': (500, 400),
                                                            'arrival_map': (960, 540)}.get(image.name)
        nav.route_glow.return_value = 100
        gauge.ratio.side_effect = lambda image: .82 if image.name == 'ground' else None
        hud.route_flight_dialog.return_value = hud.moving.return_value = False
        now = 0

        def sleep(seconds):
            nonlocal now
            now += seconds

        approach_resource(nav, gauge, hud, press, Mock(), target=(10, 20), frame=Mock(side_effect=frames),
                          cancelled=lambda: False, sleep=sleep, clock=lambda: now, poll_interval=3)
        self.assertEqual([entry.args[0] for entry in press.call_args_list], [0x10, 0x29, 0x10, 0x29])
        nav.mark_visible_odyle.assert_called_once()

    def test_unaligned_arrival_map_is_closed_before_skipping_the_target(self):
        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        frames = [SimpleNamespace(name=name, width=1920, height=1080) for name in (
            'ground', 'map', 'map', 'ground', 'unaligned', 'unaligned', 'unaligned', 'ground',
            'ground', 'unaligned', 'unaligned', 'unaligned', 'ground',
        )]
        nav.project_visible.side_effect = lambda _, image: (500, 400) if image.name == 'map' else None
        gauge.ratio.side_effect = lambda image: .82 if image.name == 'ground' else None
        hud.map_panel_visible.side_effect = lambda image: image.name == 'unaligned'
        hud.route_flight_dialog.return_value = hud.moving.return_value = False
        now = 0

        def sleep(seconds):
            nonlocal now
            now += seconds

        with self.assertRaises(ResourceArrivalUnconfirmed):
            approach_resource(nav, gauge, hud, press, Mock(), target=(10, 20), frame=Mock(side_effect=frames),
                              cancelled=lambda: False, sleep=sleep, clock=lambda: now, poll_interval=3)
        self.assertEqual([entry.args[0] for entry in press.call_args_list], [0x10, 0x29] * 3)
        nav.mark_visible_odyle.assert_called_once()

    def test_unconfirmed_mark_closes_the_map_and_checks_for_ground(self):
        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        frames = [SimpleNamespace(width=1920, height=1080) for _ in range(3)]
        nav.project_visible.return_value = (500, 400)
        nav.mark_visible_odyle.side_effect = RouteMarkerUnconfirmed('Sem marcador')
        gauge.ratio.return_value = .8
        hud.route_flight_dialog.return_value = False
        with self.assertRaises(RouteMarkerUnconfirmed):
            approach_resource(nav, gauge, hud, press, Mock(), target=(10, 20),
                              frame=Mock(side_effect=frames), cancelled=lambda: False, sleep=Mock(), clock=lambda: 0)
        press.assert_called_once_with(0x29)

    def test_unconfirmed_mark_moves_to_another_target_without_registering_collection(self):
        nav, gauge, hud, press, visits, reader = Mock(), Mock(), Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.return_value = .8
        hud.player_health.return_value = None
        visits.resting.return_value = set()
        first = ResourceNode('Od', (10, 0, 100), 100, 130, 100, True)
        second = ResourceNode('Od', (20, 0, 200), 200, 130, 200, True)
        reader.resources.return_value = ([first, second], ())
        with patch('aion.visual_odyle_route.collect_odyle', side_effect=[RouteMarkerUnconfirmed('Sem marcador'), True]) as collect:
            run_odyle_route(nav, gauge, hud, visits, press, Mock(), live_reader=reader, selected=('Od',),
                            cancelled=lambda: visits.defer.called, report=Mock(), sleep=Mock())
        self.assertEqual([call.kwargs['target'] for call in collect.call_args_list], [first.point, second.point])
        visits.defer.assert_called_once_with(second.visit_key)

    def test_route_flight_dialog_confirms_once_and_returns_airborne_state(self):
        from unittest.mock import call

        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        frames = [SimpleNamespace(name=name, width=1920, height=1080) for name in (
            'ground', 'map', 'map', 'dialog', 'air', 'air', 'arrival_map', 'air',
        )]
        nav.project_visible.side_effect = lambda frame_point, image: {
            'map': (500, 400), 'arrival_map': (960, 540),
        }.get(image.name)
        nav.route_glow.return_value = 100
        gauge.ratio.side_effect = lambda image: .82 if image.name == 'ground' else None
        gauge.airborne_ratio.side_effect = lambda image: .64 if image.name == 'air' else None
        hud.route_flight_dialog.side_effect = lambda image: image.name == 'dialog'
        hud.moving.return_value = False
        clock = [0]

        def sleep(seconds):
            clock[0] += seconds

        airborne = approach_resource(
            nav, gauge, hud, press, Mock(), target=(10, 20), frame=Mock(side_effect=frames),
            cancelled=lambda: False, sleep=sleep, clock=lambda: clock[0], poll_interval=3, min_takeoff=.70,
        )
        self.assertEqual(airborne, .64)
        self.assertEqual(press.call_args_list,
                         [call(0x10), call(0x29), call(0x09, duration=.16), call(0x10), call(0x29)])

    def test_route_flight_dialog_cancels_when_below_configured_charge(self):
        from unittest.mock import call

        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        frames = [SimpleNamespace(name=name, width=1920, height=1080) for name in (
            'ground', 'map', 'map', 'dialog', 'ground', 'ground',
        )]
        nav.project_visible.side_effect = lambda point, image: (500, 400) if image.name == 'map' else None
        gauge.ratio.side_effect = lambda image: .44 if image.name == 'ground' else None
        hud.route_flight_dialog.side_effect = lambda image: image.name == 'dialog'
        with self.assertRaises(StaminaRecoveryNeeded) as result:
            approach_resource(
                nav, gauge, hud, press, Mock(), target=(10, 20), frame=Mock(side_effect=frames),
                cancelled=lambda: False, sleep=Mock(), clock=lambda: 0, min_takeoff=.55,
            )
        self.assertTrue(result.exception.safely_landed)
        self.assertEqual(press.call_args_list, [call(0x10), call(0x29), call(0x29)])

    def test_started_route_flight_uses_v_only_for_landing(self):
        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.side_effect = [None, None, .63]
        gauge.airborne_ratio.return_value = .65
        with self.assertRaises(OdyleUnavailable) as result:
            collect_odyle(nav, gauge, hud, press, Mock(), target=(10, 20), approach=False,
                          airborne_charge=.65, verify_live=lambda point: False,
                          cancelled=lambda: False, sleep=Mock())
        self.assertTrue(result.exception.safely_landed)
        press.assert_called_once_with(0x19)

    def test_chain_changes_point_and_waits_for_flight_stamina(self):
        first, second = (20, 10), (50, 30)
        nav, gauge, hud, visits = Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        hud.player_health.return_value = None
        gauge.ratio.side_effect = [.69, .78, .83]
        visited = set()
        visits.resting.side_effect = visited.copy
        visits.defer.side_effect = visited.add
        nav.odyle_destination.side_effect = lambda resting: next(p for p in (first, second) if p not in resting)
        with patch('aion.visual_odyle_route.collect_odyle', side_effect=[True, False]) as collect:
            run_odyle_route(nav, gauge, hud, visits, Mock(), Mock(),
                            cancelled=lambda: len(visited) == 2, report=Mock(), sleep=Mock())
        self.assertEqual([call.kwargs['target'] for call in collect.call_args_list], [first, second])
        self.assertTrue(all(call.kwargs['require_visible'] for call in collect.call_args_list))
        self.assertEqual(visited, {first, second})

    def test_single_health_drop_resumes_route_without_attacking(self):
        nav, gauge, hud, visits = Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        nav.odyle_destination.return_value = (20, 10)
        visits.resting.return_value = set()
        gauge.ratio.return_value = .85
        hud.incoming_attackers.return_value = set()
        hud.player_health.side_effect = [(22000, 22000)] + [(21400, 22000)] * 8
        press = Mock()
        report = Mock()

        def collect(*args, observe, **kwargs):
            observe(Mock())
            observe(Mock())

        monitor = GatherDamageMonitor(hud, clock=Mock(side_effect=[1, 2, 3]))
        attempts = Mock(side_effect=collect)

        def collect_then_resume(*args, **kwargs):
            return True if attempts.called else attempts(*args, **kwargs)

        with patch('aion.visual_odyle_route.collect_odyle', side_effect=collect_then_resume) as runner, \
                patch('aion.visual_odyle_route.GatherDamageMonitor',
                      side_effect=[monitor, GatherDamageMonitor(hud), GatherDamageMonitor(hud)]):
            run_odyle_route(nav, gauge, hud, visits, press, Mock(),
                            cancelled=lambda: visits.defer.called, report=report, sleep=Mock())
        press.assert_not_called()
        self.assertEqual(runner.call_count, 2)
        visits.defer.assert_called_once_with((20, 10))
        report.assert_any_call('HP estabilizado no chão. Retomando a coleta.')

    def test_sustained_damage_keeps_route_paused(self):
        nav, gauge, hud = Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.return_value = .85
        hud.incoming_attackers.return_value = set()
        hud.player_health.side_effect = [(21000 - 300 * tick, 22000) for tick in range(16)]

        with self.assertRaisesRegex(RuntimeError, 'não estabilizou'):
            wait_after_damage(nav, gauge, hud, set(), cancelled=lambda: False, report=Mock(), sleep=Mock())

    def test_damage_wait_recognizes_late_attacker_after_landing(self):
        nav, gauge, hud = Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.side_effect = [None, .85]
        hud.player_health.return_value = (21000, 22000)
        old = ('outro mob', 'mensagem anterior')
        hud.incoming_attackers.return_value = {old, ('targon do pantano', 'mensagem nova')}

        self.assertEqual(wait_after_damage(nav, gauge, hud, {old}, cancelled=lambda: False,
                                           report=Mock(), sleep=Mock()), 'targon do pantano')
        hud.player_health.assert_called_once()

    def test_repeated_one_point_damage_identifies_selected_mob_without_flight_gauge_or_damage_numbers(self):
        nav, gauge, hud = Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.return_value = None
        gauge.airborne_ratio.return_value = None
        hud.incoming_attackers.return_value = set()
        hud.damage_numbers_visible.return_value = False
        hud.selected_hostile.return_value = 'targon do pantano'
        health = Mock(side_effect=[(21000, 22000), (20999, 22000)])

        attacker = wait_after_damage(nav, gauge, hud, set(), cancelled=lambda: False, report=Mock(),
                                     damaged_health=(21000, 22000), native_health=health, sleep=Mock())
        self.assertEqual(attacker.attacker, 'targon do pantano')
        self.assertTrue(attacker.visual)
        self.assertEqual(health.call_count, 2)

    def test_selected_mob_is_left_alone_after_an_isolated_drop(self):
        nav, gauge, hud = Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.return_value = .8
        hud.player_health.return_value = (21000, 22000)
        hud.incoming_attackers.return_value = set()
        hud.damage_numbers_visible.return_value = False
        hud.selected_hostile.return_value = 'targon do pantano'

        self.assertIsNone(wait_after_damage(nav, gauge, hud, set(), cancelled=lambda: False, report=Mock(),
                                           damaged_health=(21000, 22000), sleep=Mock()))
        hud.selected_hostile.assert_not_called()

    def test_damage_wait_pauses_at_critical_hp(self):
        nav, gauge, hud = Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.return_value = .85
        hud.player_health.return_value = (3000, 22000)

        with self.assertRaisesRegex(RuntimeError, 'HP crítico confirmado'):
            wait_after_damage(nav, gauge, hud, set(), cancelled=lambda: False, report=Mock(), sleep=Mock())
        hud.incoming_attackers.assert_not_called()

    def test_skip_empty_spot_before_takeoff(self):
        nav = Mock()
        nav.capture.return_value = SimpleNamespace(width=1920, height=1080), ()
        nav.project_visible.return_value = (960, 540)
        nav.route_glow.return_value = 100
        gauge = Mock()
        gauge.ratio.return_value = .85
        hud = Mock()
        hud.od_position.return_value = None
        press = Mock()
        with self.assertRaisesRegex(OdyleUnavailable, 'sem decolar') as result:
            collect_odyle(nav, gauge, hud, press, Mock(), cancelled=lambda: False,
                          require_visible=True, sleep=Mock())
        self.assertTrue(result.exception.safely_landed)
        press.assert_called_once_with(0x29)

    def test_empty_spot_gets_skipped_on_next_iteration(self):
        empty, available = (20, 10), (50, 30)
        nav, gauge, hud, visits = Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        nav.odyle_destination.side_effect = lambda resting: available if empty in resting else empty
        hud.player_health.return_value = None
        gauge.ratio.return_value = .88
        visited = set()
        visits.resting.side_effect = visited.copy
        visits.defer.side_effect = visited.add
        unavailable = OdyleUnavailable('sem Od')
        unavailable.safely_landed = True
        with patch('aion.visual_odyle_route.collect_odyle', side_effect=[unavailable, True]) as collect:
            run_odyle_route(nav, gauge, hud, visits, Mock(), Mock(),
                            cancelled=lambda: available in visited,
                            report=Mock(), sleep=Mock())
        self.assertEqual([call.kwargs['target'] for call in collect.call_args_list], [empty, available])
        self.assertEqual([call.args[0] for call in visits.defer.call_args_list], [empty, available])

    def test_single_bad_health_read_does_not_pause_route(self):
        hud = Mock()
        hud.incoming_attackers.return_value = set()
        hud.player_health.side_effect = [(22000, 22000), (21400, 22000), (22000, 22000)]
        monitor = GatherDamageMonitor(hud, clock=Mock(side_effect=[1, 2, 3]))
        for _ in range(3):
            monitor.observe(Mock())
        self.assertEqual(monitor.last, (22000, 22000))

    def test_visible_od_interrupts_walk_before_empty_catalog_point(self):
        from unittest.mock import call

        nav, gauge, hud = Mock(), Mock(), Mock()
        image = SimpleNamespace(width=1920, height=1080)
        nav.capture.return_value = image, ()
        nav.project_visible.return_value = (500, 400)
        gauge.ratio.return_value = .9
        hud.od_position.side_effect = [None, (970, 220), (972, 223), (973, 223), (974, 225)]
        press, nearby = Mock(), Mock()
        with patch('aion.visual_flight.check_flight_controls') as fly:
            collect_odyle(nav, gauge, hud, press, Mock(), cancelled=lambda: False,
                          require_visible=True, on_nearby=nearby, sleep=Mock(), clock=lambda: 0)
        nearby.assert_called_once()
        fly.assert_called_once()
        self.assertEqual(press.call_args_list, [call(0x29), call(0x1A, duration=.10)])

    def test_nearby_collection_does_not_mark_pending_catalog_point(self):
        nav, gauge, hud, visits = Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        target = (20, 10)
        nav.odyle_destination.return_value = target
        visits.resting.return_value = set()
        gauge.ratio.return_value = .9
        hud.player_health.return_value = None

        def collect(*args, on_nearby, **kwargs):
            if on_nearby is not None:
                on_nearby()
                visits.defer.assert_not_called()
            return True

        with patch('aion.visual_odyle_route.collect_odyle', side_effect=collect) as runner:
            run_odyle_route(nav, gauge, hud, visits, Mock(), Mock(),
                            cancelled=lambda: visits.defer.called, report=Mock(), sleep=Mock())
        self.assertEqual(runner.call_count, 2)
        self.assertIsNone(runner.call_args.kwargs['on_nearby'])
        visits.defer.assert_called_once_with(target)

    def test_route_with_live_reader_waits_without_using_saved_destination(self):
        nav, gauge, hud, visits, reader = Mock(), Mock(), Mock(), Mock(), Mock()
        visits.resting.return_value = set()
        reader.nearest.return_value = None
        nav.capture.return_value = Mock(), ()
        gauge.ratio.return_value = .90
        stopped = False

        def sleep(_):
            nonlocal stopped
            stopped = True

        report = Mock()
        run_odyle_route(nav, gauge, hud, visits, Mock(), Mock(),
                        cancelled=lambda: stopped, report=report, sleep=sleep, live_reader=reader)
        nav.odyle_destination.assert_not_called()
        self.assertIn('Nenhum Od ativo', report.call_args.args[0])

    def test_live_route_does_not_send_map_key_from_an_unrecognized_menu(self):
        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = SimpleNamespace(width=1920, height=1080), ()
        nav.project_visible.return_value = None
        gauge.ratio.return_value = None
        with self.assertRaisesRegex(RuntimeError, 'Feche os menus'):
            collect_odyle(nav, gauge, hud, press, Mock(), cancelled=lambda: False,
                          verify_live=Mock(), sleep=Mock())
        press.assert_not_called()

    def test_named_incoming_hit_interrupts_on_first_hp_drop(self):
        hud = Mock()
        hud.player_health.side_effect = [(22223, 22223), (22130, 22223)]
        hud.incoming_attackers.side_effect = [set(), {('targon do pantano', 'nova mensagem')}]
        monitor = GatherDamageMonitor(hud, clock=Mock(side_effect=[1.0, 1.3]))
        monitor.observe(Mock())
        with self.assertRaises(GatherUnderAttack) as raised:
            monitor.observe(Mock())
        self.assertEqual(raised.exception.attacker, 'targon do pantano')

    def test_ground_hit_with_selected_hostile_works_without_a_combat_log(self):
        hud = Mock()
        hud.player_health.side_effect = [(22223, 22223), (21568, 22223)]
        hud.incoming_attackers.return_value = set()
        hud.damage_numbers_visible.return_value = True
        hud.selected_hostile.return_value = 'targon do pantano'
        monitor = GatherDamageMonitor(hud, on_ground=lambda image: True, clock=Mock(side_effect=[1, 1.3]))
        image = Mock()

        monitor.observe(image)
        with self.assertRaises(GatherUnderAttack) as raised:
            monitor.observe(image)
        self.assertEqual(raised.exception.attacker, 'targon do pantano')

    def test_visual_hit_during_flight_does_not_trigger_retaliation(self):
        hud = Mock()
        hud.player_health.side_effect = [(22223, 22223), (21568, 22223)]
        hud.incoming_attackers.return_value = set()
        hud.damage_numbers_visible.return_value = True
        monitor = GatherDamageMonitor(hud, on_ground=lambda image: False, clock=Mock(side_effect=[1, 1.3]))

        monitor.observe(Mock())
        monitor.observe(Mock())
        hud.selected_hostile.assert_not_called()

    def test_defense_does_not_attack_other_hostile_or_continue_after_defeat(self):
        from unittest.mock import call

        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.return_value = .8
        hud.player_health.return_value = (21000, 22000)
        hud.moving.return_value = False
        hud.selected_aggressive.side_effect = [False, True]
        hud.defeat_messages.side_effect = [set(), {'voce derrotou targon do pantano'}]
        defend_against('targon do pantano', nav, gauge, hud, press,
                       cancelled=lambda: False, report=Mock(), sleep=Mock(), clock=lambda: 0)
        self.assertEqual(press.call_args_list, [call(0x2B), call(0x1E)])

    def test_defense_uses_the_configured_slots_and_waits_until_defeat(self):
        nav, gauge, hud = Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.return_value = .8
        hud.player_health.return_value = (21000, 22000)
        hud.moving.return_value = False
        hud.selected_aggressive.return_value = True
        pressed = []
        elapsed = [0.0]
        hud.defeat_messages.side_effect = lambda *args: {'voce derrotou targon'} if len(pressed) >= 3 else set()

        def sleep(seconds):
            elapsed[0] += seconds

        defend_against('targon', nav, gauge, hud, lambda key: pressed.append((key, elapsed[0])),
                       combo=((7, .6), (4, 1.1)), cancelled=lambda: False, report=Mock(),
                       sleep=sleep, clock=lambda: elapsed[0])
        self.assertEqual([key for key, _ in pressed], [0x24, 0x21, 0x24])
        self.assertGreaterEqual(pressed[1][1] - pressed[0][1], .6)
        self.assertGreaterEqual(pressed[2][1] - pressed[1][1], 1.1)

    def test_low_stamina_keeps_flying_until_game_returns_to_ground(self):
        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = SimpleNamespace(width=1920, height=1080), ()
        nav.project_visible.return_value = (960, 540)
        nav.route_glow.return_value = 100
        gauge.ratio.side_effect = [.90, .92, .05, .05]
        gauge.airborne_ratio.side_effect = [.78, .20, None]
        hud.odyle_receipts.return_value = set()
        hud.od_position.return_value = (960, 400)
        hud.gather_action.return_value = False
        hud.gather_prompt.return_value = False

        with self.assertRaises(StaminaRecoveryNeeded) as result:
            collect_odyle(nav, gauge, hud, press, Mock(), cancelled=lambda: False,
                          target=(20, 10), sleep=Mock())
        self.assertTrue(result.exception.safely_landed)
        self.assertEqual([call.args[0] for call in press.call_args_list], [0x29, 0x19, 0x15])

    def test_stamina_depletion_waits_for_custom_takeoff_minimum(self):
        nav, gauge, hud, visits, reader = Mock(), Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.side_effect = [.91, .58, .79, .82]
        hud.player_health.return_value = None
        visits.resting.return_value = set()
        reader.nearest.return_value = (20, 10)
        low = StaminaRecoveryNeeded(.04, already_grounded=True)

        with patch('aion.visual_odyle_route.collect_odyle', side_effect=[low, True]) as collect:
            run_odyle_route(nav, gauge, hud, visits, Mock(), Mock(),
                            cancelled=lambda: visits.defer.called, report=Mock(), sleep=Mock(),
                            live_reader=reader, min_takeoff=.80)
        self.assertEqual(reader.nearest.call_count, 2)
        self.assertEqual(collect.call_count, 2)
        self.assertEqual(collect.call_args.kwargs['min_takeoff'], .80)
        visits.defer.assert_called_once_with((20, 10))

    def test_route_retries_read_and_selects_only_enabled_resource_while_low_on_stamina(self):
        nav, gauge, hud, visits, reader = Mock(), Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = Mock(), ()
        gauge.ratio.return_value = .35
        hud.player_health.return_value = None
        visits.resting.return_value = set()
        od = ResourceNode('Od', (5, 0, 900), 10, 130, 900, True)
        coriolus = ResourceNode('Coriolus', (10, 0, 0), 20, 130, 0, True)
        diamond = ResourceNode('Diamante', (20, 0, 0), 30, 130, 0, True)
        reader.resources.side_effect = [ResourceReadInterrupted('299'), ([od, coriolus, diamond], ())]
        report = Mock()

        with patch('aion.visual_odyle_route.collect_resource', return_value=True) as collect_ground, \
                patch('aion.visual_odyle_route.collect_odyle') as collect_air:
            run_odyle_route(nav, gauge, hud, visits, Mock(), Mock(), cancelled=lambda: visits.defer.called,
                            report=report, sleep=Mock(), live_reader=reader, selected=('Od', 'Diamante'))
        self.assertEqual(collect_ground.call_args.args[5], diamond)
        collect_air.assert_not_called()
        visits.defer.assert_called_once_with(diamond.visit_key)
        self.assertIn('299', report.call_args_list[0].args[0])

    def test_ground_resource_confirms_pickup_without_opening_wings(self):
        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = SimpleNamespace(width=1920), ()
        gauge.ratio.return_value = .15
        hud.gather_action.return_value = True
        hud.resource_receipts.side_effect = [set(), {'obteve coriolus'}]
        node = ResourceNode('Coriolus', (20, 10, 0), 30, 130, 0, True)
        confirmed = collect_resource(nav, gauge, hud, press, Mock(), node, lambda: [node],
                                     cancelled=lambda: False, observe=Mock(), min_takeoff=.70, sleep=Mock())
        self.assertTrue(confirmed)
        press.assert_called_once_with(0x09, duration=.16)

    def test_wait_for_focus_reports_each_second_and_stops_at_foreground(self):
        from aion.visual_odyle_route import wait_for_focus

        now = 0.0

        def sleep(delay):
            nonlocal now
            now += delay

        seconds = []
        returned = wait_for_focus(lambda: now >= 3, lambda: False, seconds.append,
                                  clock=lambda: now, sleep=sleep)
        self.assertTrue(returned)
        self.assertEqual(seconds, [12, 11, 10])
