import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from aion.live_odyle_reader import ResourceNode
from aion.visual_gather_hud import GatherHud
from aion.visual_odyle_route import GatherUnderAttack, reenter_after_inactivity, run_odyle_route
from aion.visual_route_catalog import RouteCatalog, RoutePolicy, RouteSession


class VisualRouteTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.catalog = RouteCatalog(self.directory / 'nodes.sqlite3')
        self.route = self.catalog.create('Verteron', 'Pantano')
        self.first = ResourceNode('Od', (0, 0, 800), 900, 100, 800, True)
        self.second = ResourceNode('Diamante', (600, 0, 0), 650, 100, 0, True)
        self.now = 1000

    def session(self, policy=None):
        return RouteSession(self.catalog, self.route, policy, clock=lambda: self.now, wall=lambda: self.now)

    def test_round_trip_is_idempotent_and_preserves_order(self):
        self.catalog.add_nodes(self.route, [self.second, self.first])
        self.catalog.configure(self.route, 'Pantano', RoutePolicy(radius=300, explore=True))
        path = self.directory / 'route.json'
        self.catalog.export_file(self.route, path)
        destination = RouteCatalog(self.directory / 'other.sqlite3')
        imported = destination.import_file(path)
        self.assertEqual(imported, destination.import_file(path))
        self.assertEqual(['Diamante', 'Od'], [point.name for point in destination.points(imported)])
        self.assertEqual(300, destination.policy(imported).radius)

    def test_failures_disable_a_member_without_disabling_other_routes(self):
        self.catalog.add_nodes(self.route, [self.second])
        alternate = self.catalog.create('Verteron', 'Reserva')
        self.catalog.add_nodes(alternate, [self.second])
        session = self.session(RoutePolicy(disable_after=2, failure_limit=2))
        session.candidates([self.second])
        for _ in range(2):
            session.finish(self.second, 'falha')
        self.assertTrue(self.catalog.points(self.route)[0].disabled)
        self.assertFalse(self.catalog.points(alternate)[0].disabled)
        self.assertEqual(1300, session.wait_until)
        self.catalog.edit_point(self.route, self.catalog.points(self.route)[0].key)
        self.assertFalse(self.catalog.points(self.route)[0].disabled)

    def test_radius_and_ground_policy_require_confirmed_location(self):
        self.catalog.add_nodes(self.route, [self.first, self.second])
        session = self.session(RoutePolicy(radius=7, flight='ground'))
        self.assertEqual([], session.candidates([self.first, self.second]))
        self.assertEqual([self.second], session.candidates([self.first, self.second], (0, 0, 0)))
        self.assertEqual([self.second], session.candidates([self.first, self.second], (10_000, 0, 0)))

    def test_persistent_rest_after_collection_and_rotation(self):
        self.catalog.add_nodes(self.route, [self.first, self.second])
        session = self.session(RoutePolicy(cooldown=80))
        self.assertEqual([self.first, self.second], session.candidates([self.second, self.first]))
        session.begin(self.first)
        session.finish(self.first, 'coletado')
        self.assertEqual([self.second], self.session().candidates([self.first, self.second]))
        self.now += 81
        self.assertEqual([self.second, self.first], session.candidates([self.first, self.second]))

    def test_combat_interrupts_then_returns_to_same_live_destination(self):
        self.catalog.add_nodes(self.route, [self.first, self.second])
        session = RouteSession(self.catalog, self.route)
        reader = Mock()
        reader.resources.return_value = ([self.second, self.first], ())
        nav = Mock()
        nav.capture.return_value = (object(), None)
        gauge = Mock()
        gauge.ratio.return_value = .90
        gauge.airborne_ratio.return_value = None
        hud = Mock()
        hud.map_panel_visible.return_value = False
        hud.route_flight_dialog.return_value = False
        order = []
        visits = Mock()
        visits.resting.return_value = set()

        def collect_od(*args, **kwargs):
            order.append('Od')
            if order == ['Od']:
                raise GatherUnderAttack('Targon', [10, 20])
            return True

        def collect_ground(*args, **kwargs):
            order.append('Diamante')
            return True

        def defend(*args, **kwargs):
            order.append('Targon')
            self.assertEqual(self.first.position, session.resume_target[1:])

        with patch('aion.visual_odyle_route.GatherDamageMonitor'), \
             patch('aion.visual_odyle_route.collect_odyle', side_effect=collect_od), \
             patch('aion.visual_odyle_route.collect_resource', side_effect=collect_ground), \
             patch('aion.visual_odyle_route.defend_against', side_effect=defend):
            run_odyle_route(nav, gauge, hud, visits, Mock(), Mock(), live_reader=reader,
                            selected=('Od', 'Diamante'), cancelled=lambda: len(order) > 3 and session.resume_target is None,
                            report=Mock(), sleep=lambda seconds: None, session=session)
        self.assertEqual(['Od', 'Targon', 'Od', 'Diamante'], order)
        self.assertEqual([1, 1], [point.collected for point in self.catalog.points(self.route)])

    def test_reentry_sends_one_input_per_observed_stage(self):
        hud = Mock()
        nav = Mock()
        nav.capture.return_value = (None, None)
        hud.reentry_stage.side_effect = ['inatividade', 'servidor', 'servidor', 'personagem', 'personagem']
        press = Mock()
        self.assertTrue(reenter_after_inactivity(nav, hud, press, cancelled=lambda: False,
                        paused=lambda: False, valid_player=lambda: True, report=Mock()))
        self.assertEqual([0x09, 0x09, 0x09], [call.args[0] for call in press.call_args_list])
        press.reset_mock()
        hud.reentry_stage.side_effect = None
        hud.reentry_stage.return_value = None
        self.assertFalse(reenter_after_inactivity(nav, hud, press, cancelled=lambda: False,
                         paused=lambda: False, valid_player=lambda: True, report=Mock()))
        press.assert_not_called()

    def test_minimap_confirmation_is_limited_to_configured_crop(self):
        from PIL import Image

        icon = Image.new('L', (14, 14), 0)
        icon.putdata([(i * 31 + i // 7 * 51) % 256 for i in range(196)])
        icon.save(self.directory / 'icon.png')
        profile = self.directory / 'region.json'
        profile.write_text(json.dumps({'minimap_od': {'bounds': [.5, 0, 1, .5], 'template': 'icon.png'}}))
        frame = Image.new('L', (160, 120), 35)
        frame.paste(icon, (10, 10))
        hud = object.__new__(GatherHud)
        hud.load_minimap(profile)
        self.assertFalse(hud.minimap_has_od(frame))
        frame.paste(icon, (100, 10))
        self.assertTrue(hud.minimap_has_od(frame))

    def test_hud_notice_requires_specific_text(self):
        hud = object.__new__(GatherHud)
        hud.lines = Mock(return_value=['Mochila cheia'])
        self.assertIn('Mochila cheia', hud.route_notice(object()))
        hud.lines.return_value = ['Inventário do personagem']
        self.assertIsNone(hud.route_notice(object()))
        self.assertFalse(hud.loot_prompt(object()))
        hud.lines.return_value = ['F Saquear']
        self.assertTrue(hud.loot_prompt(object()))


if __name__ == '__main__':
    unittest.main()
