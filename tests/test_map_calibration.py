import unittest
import random
import json
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from aion.map_calibration import MapCalibration, align_catalog_points
from aion.visual_map_navigation import RouteMarkerUnconfirmed, VisualMapNavigation


class MapCalibrationTests(unittest.TestCase):
    landmarks = [
        ((0, 0), (200, 400)),
        ((10000, 10000), (300, 300)),
        ((20000, -10000), (400, 500)),
    ]

    def calibration(self):
        return MapCalibration.fit((800, 600), self.landmarks, (100, 0, 799, 599))

    def test_zoomed_zumion_map_projects_visible_points_and_rejects_offscreen_target(self):
        path = Path(__file__).resolve().parents[1] / 'data' / 'gather_map.json'
        profile = json.loads(path.read_text(encoding='utf-8'))
        with Image.open(path.with_suffix('.png')) as source:
            reference = source.convert('RGB')
        calibration = MapCalibration.fit(reference.size, profile['landmarks'], profile['click_bounds'])
        zoom, dx, dy = 2.30, -2592, -2449
        frame = reference.transform((1920, 1080), Image.Transform.AFFINE,
                                    (1 / zoom, 0, -dx / zoom, 0, 1 / zoom, -dy / zoom),
                                    resample=Image.Resampling.BILINEAR)
        nav = VisualMapNavigation(calibration, reference, profile['patches'], None, None, None, None)
        px, py = 1550, 1247
        x0, y0 = calibration.world_origin
        sx, sy = calibration.screen_origin
        scale_x, scale_y = calibration.scale
        village = (x0 + (px - sx) / scale_x, y0 + (py - sy) / scale_y)
        projected = nav.project_visible(village, frame)
        self.assertIsNotNone(projected)
        self.assertAlmostEqual(projected[0], px * zoom + dx, delta=4)
        self.assertAlmostEqual(projected[1], py * zoom + dy, delta=4)
        self.assertTrue(nav.destination_outside_view(calibration.world_origin, frame))

    def test_atlas_alignment_refines_offset_and_excludes_unmatched_nodes(self):
        pixels = {1: (0, 0), 2: (10, 0), 3: (0, 10), 4: (90, 70)}
        world = [(100, -200), (1910, -200), (100, 1610)]
        matches, offset = align_catalog_points(pixels, world, 181, (110, -210))
        self.assertEqual(matches, dict(zip((1, 2, 3), world)))
        self.assertEqual(offset, (100, -200))
        with self.assertRaises(ValueError):
            align_catalog_points(pixels, world, 181, (1100, -1210))

    def test_projects_the_world_point_with_inverted_screen_y(self):
        calibration = self.calibration()
        self.assertEqual(calibration.click_point((5000, 5000, 1200), (800, 600)), (250, 350))
        self.assertIsNone(calibration.click_point((5000, 5000), (1920, 1080)))
        self.assertIsNone(calibration.click_point((5000, 50000), (800, 600)))

    def test_rejects_reference_from_another_zoom_or_offset(self):
        references = [*self.landmarks, ((30000, 30000), (500, 150))]
        with self.assertRaises(ValueError):
            MapCalibration.fit((800, 600), references, (100, 0, 799, 599))

    def test_rejects_a_changed_patch_before_allowing_the_click(self):
        reference = Image.linear_gradient('L').resize((800, 600))
        patches = [(150, 30, 250, 130), (400, 200, 500, 300), (540, 350, 650, 450)]
        calibration = self.calibration()
        self.assertEqual(calibration.verified_click_point((5000, 5000), reference.copy(), reference, patches),
                         (250, 350))
        changed = reference.copy()
        changed.paste(255, patches[1])
        self.assertIsNone(calibration.verified_click_point((5000, 5000), changed, reference, patches))

    def test_visual_route_marks_verified_client_coordinates_and_closes_map(self):
        calibration = Mock()
        calibration.verified_click_point.side_effect = [None, (250, 350)]
        capture = Mock(return_value=(Mock(), (100, 200, 900, 800)))
        keys, click = Mock(), Mock(return_value=True)
        navigation = VisualMapNavigation(calibration, Mock(), (), capture, keys, click, lambda: True)
        with patch('aion.visual_map_navigation.time.sleep'):
            self.assertEqual(navigation.mark((5000, 5000, 0)), (250, 350))
        click.assert_called_once_with(350, 550)
        self.assertEqual([call.args[0] for call in keys.call_args_list], [0x32, 0x01])

    def test_route_confirms_a_small_marker_after_the_initial_wait(self):
        point = (250, 350)
        before = Image.new('RGB', (800, 600), (49, 62, 40))
        after = before.copy()
        draw = ImageDraw.Draw(after)
        draw.polygon([(240, 350), (245, 345), (250, 350), (245, 355)], fill=(112, 166, 190))
        draw.rectangle((244, 349, 246, 351), fill=(214, 235, 252))
        bounds = (100, 200, 900, 800)
        capture = Mock(side_effect=[(before, bounds)] * 12 + [(after, bounds)])
        calibration = Mock()
        calibration.verified_click_point.return_value = point
        click = Mock()
        nav = VisualMapNavigation(calibration, before, (), capture, Mock(), click, lambda: True)

        with patch('aion.visual_map_navigation.time.sleep'):
            self.assertEqual(nav.mark_visible_odyle(click, target=(5000, 5000)), point)
        click.assert_called_once_with(350, 550)

    def test_route_requires_new_marker_evidence_near_the_target(self):
        image = Image.new('RGB', (800, 600), (49, 62, 40))
        ImageDraw.Draw(image).rectangle((235, 335, 265, 365), fill=(95, 180, 240))
        calibration = Mock()
        calibration.verified_click_point.return_value = (250, 350)
        click = Mock()
        nav = VisualMapNavigation(calibration, image, (), lambda: (image, (0, 0, 800, 600)),
                                  Mock(), click, lambda: True)

        with patch('aion.visual_map_navigation.time.sleep'), self.assertRaises(RouteMarkerUnconfirmed):
            nav.mark_visible_odyle(click, target=(5000, 5000))
        click.assert_called_once_with(250, 350)

    def test_map_registration_projects_after_pan_and_resolution_change(self):
        random_values = random.Random(17)
        terrain = Image.frombytes('L', (100, 75), bytes(random_values.randrange(256) for _ in range(7500)))
        reference = terrain.resize((800, 600))
        moved = Image.new('L', reference.size)
        moved.paste(reference, (32, -16))
        frame = moved.resize((600, 450))
        patches = [(150, 30, 250, 130), (400, 200, 500, 300), (540, 350, 650, 450)]
        point = self.calibration().verified_click_point((5000, 5000), frame, reference, patches)
        self.assertEqual(point, (212, 250))

    def test_map_registration_handles_an_explicit_zoom_change(self):
        random_values = random.Random(18)
        terrain = Image.frombytes('L', (100, 75), bytes(random_values.randrange(256) for _ in range(7500)))
        reference = terrain.resize((800, 600))
        zoom = 1.2
        frame = reference.transform(reference.size, Image.Transform.AFFINE,
                                    (1 / zoom, 0, 400 * (1 - 1 / zoom), 0,
                                     1 / zoom, 300 * (1 - 1 / zoom)),
                                    resample=Image.Resampling.BILINEAR)
        patches = [(150, 80, 250, 180), (400, 200, 500, 300), (540, 350, 650, 450)]
        self.assertEqual(self.calibration().verified_zoomed_click_point(
            (5000, 5000), frame, reference, patches, [zoom]), (220, 360))

    def test_odyle_route_skips_recently_collected_point_until_rest_expires(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from aion.visual_odyle_visits import OdyleVisits

        first, second = (5000, 5000), (7000, 5000)
        calibration = self.calibration()
        nav = VisualMapNavigation(calibration, Mock(size=calibration.size), (), None, None, None, None,
                                  aerial_odyle=[first, second])
        collected = nav.odyle_destination()
        alternative = second if collected == first else first
        now = 1000
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'visits.json'
            visits = OdyleVisits(path, clock=lambda: now)
            visits.defer(collected)
            self.assertEqual(nav.odyle_destination(visits.resting()), alternative)
            now += 300
            self.assertEqual(nav.odyle_destination(visits.resting()), collected)

    def test_preview_reads_map_without_sending_input(self):
        calibration = Mock()
        calibration.verified_click_point.return_value = (250, 350)
        capture = Mock(return_value=(Mock(), (0, 0, 800, 600)))
        keys, click = Mock(), Mock()
        nav = VisualMapNavigation(calibration, Mock(), (), capture, keys, click, lambda: False)
        self.assertEqual(nav.preview((5000, 5000, 0)), (250, 350))
        capture.assert_called_once()
        keys.assert_not_called()
        click.assert_not_called()

    def test_visual_route_rejects_outside_destination_before_opening_map(self):
        calibration = Mock()
        calibration.click_point.return_value = None
        capture, keys, click = Mock(), Mock(), Mock()
        navigation = VisualMapNavigation(calibration, Mock(), (), capture, keys, click, lambda: True)
        with self.assertRaisesRegex(RuntimeError, 'fora da'):
            navigation.mark((90000, 90000, 0))
        capture.assert_not_called()
        keys.assert_not_called()
        click.assert_not_called()

    def test_visual_route_does_not_click_after_losing_foreground(self):
        click = Mock()
        foreground = Mock(side_effect=[True, False])
        calibration = Mock()
        calibration.verified_click_point.return_value = (250, 350)
        navigation = VisualMapNavigation(calibration, Mock(), (),
                                        lambda: (Mock(), (0, 0, 800, 600)), Mock(), click, foreground)
        with self.assertRaises(RuntimeError):
            navigation.mark((5000, 5000, 0))
        click.assert_not_called()

    def test_visual_route_with_custom_hotkey_refuses_unmatched_map(self):
        calibration = Mock()
        calibration.verified_click_point.return_value = None
        keys, click = Mock(), Mock()
        navigation = VisualMapNavigation(calibration, Mock(), (),
                                        lambda: (Mock(), (0, 0, 800, 600)),
                                        keys, click, lambda: True, map_scan=0x31)
        with patch('aion.visual_map_navigation.time.sleep'), self.assertRaisesRegex(RuntimeError, 'calibração'):
            navigation.mark((5000, 5000, 0))
        keys.assert_called_once_with(0x31)
        click.assert_not_called()
