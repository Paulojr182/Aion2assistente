import unittest

from PIL import Image

from aion.flight_gauge import FlightGauge


class FlightGaugeTests(unittest.TestCase):
    def setUp(self):
        self.empty = Image.new('RGB', (120, 60), (10, 20, 30))
        self.anchor = (5, 5, 20, 30)
        self.empty.paste((240, 240, 240), (5, 5, 12, 30))
        self.boxes = [(30 + i * 4, 20, 33 + i * 4, 23) for i in range(20)]
        self.full = self.frame(20)
        self.gauge = FlightGauge(self.full, self.empty, self.boxes, self.anchor)

    def frame(self, filled):
        frame = self.empty.copy()
        for box in self.boxes[:filled]:
            frame.paste((60, 220, 240), box)
        return frame

    def test_distinguishes_below_at_and_above_seventy_percent(self):
        self.assertEqual(self.gauge.ratio(self.frame(13)), 0.65)
        self.assertEqual(self.gauge.ratio(self.frame(14)), 0.70)
        self.assertEqual(self.gauge.ratio(self.frame(15)), 0.75)

    def test_does_not_estimate_a_missing_or_unrecognizable_gauge(self):
        obscured = self.frame(14)
        obscured.paste((250, 30, 40), self.boxes[8])
        self.assertIsNone(self.gauge.ratio(obscured))
        reverse = self.frame(14)
        reverse.paste((60, 220, 240), self.boxes[-1])
        self.assertIsNone(self.gauge.ratio(reverse))
        frame = self.frame(20)
        frame.paste((0, 0, 0), self.anchor)
        self.assertIsNone(self.gauge.ratio(frame))


class VisualFlightTests(unittest.TestCase):
    def test_collection_prompt_parser_accepts_correlated_ocr_text(self):
        from aion.visual_gather_hud import GatherHud

        for label in ('F Coletar', '[F] Coletar Od', 'Odyle F Co let ar'):
            self.assertTrue(GatherHud.collection_label(label), label)
        for label in ('F', 'F Confirmar', 'Coletando Od', 'Coletar Od no mapa'):
            self.assertFalse(GatherHud.collection_label(label), label)

    def test_odyle_uses_key_matched_context_after_visual_prompt_is_unreadable(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from aion.visual_flight import collect_odyle

        nav, gauge, hud, press = Mock(), Mock(), Mock(), Mock()
        nav.capture.return_value = SimpleNamespace(width=1920, height=1080), ()
        gauge.ratio.side_effect = [None, .84]
        gauge.airborne_ratio.return_value = .64
        hud.od_position.return_value = None
        hud.gather_action.return_value = hud.gather_prompt.return_value = False
        hud.odyle_receipts.side_effect = lambda frame: (
            {'obteve od'} if any(call.args[0] == 0x09 for call in press.call_args_list) else set()
        )
        native_prompt = Mock(return_value=True)
        now = 0

        def sleep(seconds):
            nonlocal now
            now += seconds

        self.assertTrue(collect_odyle(
            nav, gauge, hud, press, Mock(), cancelled=lambda: False, target=(10, 20),
            approach=False, airborne_charge=.64, verify_live=lambda point: True,
            confirm_context=native_prompt, sleep=sleep, clock=lambda: now,
        ))
        native_prompt.assert_called_once()
        self.assertEqual([call.args[0] for call in press.call_args_list][-2:], [0x09, 0x19])

    def test_landing_retries_v_only_when_fresh_motion_still_shows_flight(self):
        from unittest.mock import Mock
        from aion.visual_flight import finish_collection_landing

        gauge = Mock()
        gauge.ratio.return_value = gauge.airborne_ratio.return_value = None
        pressed_at = []
        now = 0.0

        def sleep(seconds):
            nonlocal now
            now += seconds

        def read_movement():
            stamp = int(now * 2) / 2
            if len(pressed_at) < 2:
                return 5, stamp
            return (3 if stamp < pressed_at[-1] + 1 else 1), stamp

        landed = finish_collection_landing(
            Mock(return_value=(None, None)), gauge, lambda key: pressed_at.append(now),
            read_movement=read_movement, read_height=lambda frame: None, cancelled=lambda: False,
            sleep=sleep, clock=lambda: now, report=Mock(),
        )
        self.assertTrue(landed)
        self.assertEqual(len(pressed_at), 2)
        self.assertGreaterEqual(pressed_at[1] - pressed_at[0], 1.2)

    def test_landing_waits_for_long_fall_without_toggling_again(self):
        from unittest.mock import Mock
        from aion.visual_flight import finish_collection_landing

        gauge, press, report = Mock(), Mock(), Mock()
        gauge.ratio.return_value = None
        gauge.airborne_ratio.return_value = .15
        now = 0.0

        def sleep(seconds):
            nonlocal now
            now += seconds

        self.assertTrue(finish_collection_landing(
            Mock(return_value=(None, None)), gauge, press,
            read_movement=lambda: (3 if now < 8 else 1, now), read_height=lambda frame: None,
            cancelled=lambda: False, sleep=sleep, clock=lambda: now, report=report,
        ))
        press.assert_not_called()
        report.assert_called_once()

    def test_low_or_unreadable_stamina_never_sends_takeoff(self):
        from unittest.mock import Mock
        from aion.visual_flight import check_flight_controls

        for reading in (.69, None):
            with self.subTest(reading=reading):
                gauge = Mock()
                gauge.ratio.side_effect = [.78, reading]
                press = Mock()
                with self.assertRaises(RuntimeError):
                    check_flight_controls(Mock(return_value=(None, None)), gauge, press, sleep=Mock())
                press.assert_not_called()

    def test_visual_takeoff_ascent_and_landing(self):
        from unittest.mock import Mock, call
        from aion.visual_flight import check_flight_controls

        gauge = Mock()
        gauge.ratio.side_effect = [.90, .88, None, None, None, .85]
        gauge.airborne_ratio.side_effect = [.85, .80]
        press = Mock()
        result = check_flight_controls(Mock(return_value=(None, None)), gauge, press, sleep=Mock(),
                                       read_height=Mock(side_effect=[12.0, 2.5, 2.0]))
        self.assertEqual(result, (.88, .85))
        self.assertEqual(press.call_args_list, [
            call(0x19), call(0x15, modifiers=1, duration=.65),
            call(0x09, modifiers=1, duration=.75), call(0x19),
        ])

    def test_odyle_requires_prompt_and_new_receipt_before_landing(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from aion.visual_flight import collect_odyle

        image = SimpleNamespace(width=1920, height=1080)
        nav = Mock()
        nav.capture.return_value = image, (0, 0, 1920, 1080)
        nav.project_visible.return_value = (960, 540)
        nav.route_glow.return_value = 100
        gauge = Mock()
        gauge.ratio.side_effect = [.90, .92, None, .83]
        gauge.airborne_ratio.return_value = .88
        hud = Mock()
        hud.od_position.return_value = (960, 400)
        hud.gather_action.return_value = False
        hud.gather_prompt.side_effect = [False, True, True]
        hud.odyle_receipts.side_effect = [set()] + [{'obteve odyle'}] * 20
        press = Mock()

        now = 0.0

        def sleep(duration):
            nonlocal now
            now += duration

        collect_odyle(nav, gauge, hud, press, Mock(), cancelled=lambda: False,
                      sleep=sleep, clock=lambda: now)
        self.assertEqual([call.args[0] for call in press.call_args_list],
                         [0x29, 0x19, 0x15, 0x09, 0x19])
        self.assertEqual(press.call_args_list[3].kwargs, {'duration': .16})
        self.assertEqual(hud.gather_prompt.call_count, 2)
        self.assertGreater(hud.odyle_receipts.call_count, 2)
        self.assertLess(now, 3)

    def test_never_retracts_wings_without_reliable_landing_height(self):
        from unittest.mock import Mock, call
        from aion.visual_flight import check_flight_controls

        gauge = Mock()
        gauge.ratio.side_effect = [.92, .9] + [None] * 32
        gauge.airborne_ratio.return_value = .8
        press = Mock()
        with self.assertRaisesRegex(RuntimeError, 'pouso'):
            check_flight_controls(
                Mock(return_value=(None, None)), gauge, press,
                read_height=Mock(return_value=None), sleep=Mock(),
            )
        self.assertEqual(press.call_args_list.count(call(0x19)), 1)
        self.assertIn(call(0x09, modifiers=1, duration=.75), press.call_args_list)


    def test_odyle_collects_again_after_receipt_without_closing_wings(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from aion.visual_flight import collect_odyle

        nav = Mock()
        nav.capture.return_value = SimpleNamespace(width=1920, height=1080), (0, 0, 1920, 1080)
        nav.project_visible.return_value = (960, 540)
        nav.route_glow.return_value = 100
        gauge = Mock()
        gauge.ratio.side_effect = [.93, .94, None, .81]
        gauge.airborne_ratio.return_value = .85
        hud = Mock()
        hud.od_position.return_value = (960, 420)
        hud.gather_prompt.return_value = True
        press = Mock()
        attempts = lambda: sum(item.args == (0x09,) and item.kwargs == {'duration': .16}
                               for item in press.call_args_list)
        hud.gather_action.side_effect = lambda _: attempts() < 2
        hud.odyle_receipts.side_effect = (
            lambda _: {f'obteve od {attempts()}'} if attempts() > 0 else set()
        )
        now = 0.0

        def sleep(duration):
            nonlocal now
            now += duration

        collect_odyle(nav, gauge, hud, press, Mock(), cancelled=lambda: False, sleep=sleep, clock=lambda: now)
        self.assertEqual(attempts(), 2)
        self.assertEqual([item.args[0] for item in press.call_args_list], [0x29, 0x19, 0x09, 0x09, 0x19])

    def test_failed_collection_retracts_wings_and_checks_ground(self):
        from unittest.mock import Mock, call
        from aion.visual_flight import check_flight_controls

        gauge = Mock()
        gauge.ratio.side_effect = [.93, .94, None, .40]
        gauge.airborne_ratio.side_effect = [.85, .375]
        press = Mock()
        with self.assertRaisesRegex(RuntimeError, 'Falha na leitura.*Pouso confirmado'):
            check_flight_controls(
                Mock(return_value=(None, None)), gauge, press,
                collect=Mock(side_effect=RuntimeError('Falha na leitura.')), sleep=Mock(),
            )
        self.assertEqual(press.call_args_list, [call(0x19), call(0x19)])

    def test_confirmed_attack_blocks_v_before_takeoff(self):
        from unittest.mock import Mock
        from aion.visual_flight import check_flight_controls
        from aion.visual_odyle_route import GatherUnderAttack

        gauge, press = Mock(), Mock()
        gauge.ratio.return_value = .98
        with self.assertRaises(GatherUnderAttack):
            check_flight_controls(Mock(return_value=(None, None)), gauge, press, sleep=Mock(),
                                  before_takeoff=Mock(side_effect=GatherUnderAttack('targon')))
        press.assert_not_called()

    def test_airborne_arc_is_found_when_it_moves_with_the_camera(self):
        from pathlib import Path
        from PIL import ImageDraw
        from aion.visual_flight import load_wing_ring

        data = Path(__file__).resolve().parents[1] / 'data'
        gauge = load_wing_ring(data)
        frame = Image.new('RGB', (1920, 1080), (20, 24, 30))
        with Image.open(data / 'visual_flight_air_hud.png') as ref:
            frame.paste(ref.convert('RGB'), gauge.box[:2])
        dx, dy = 24, -58
        ImageDraw.Draw(frame).line([(x + dx, y + dy) for y, x in gauge.air_arc[4:]],
                                   fill=(70, 235, 245), width=3)
        self.assertGreaterEqual(gauge.airborne_ratio(frame), .70)
        self.assertLessEqual(abs(gauge.air_offset[0] - dx), 4)
        self.assertLessEqual(abs(gauge.air_offset[1] - dy), 5)
        frame.paste(gauge.reference, gauge.box[:2])
        self.assertIsNone(gauge.airborne_ratio(frame))
