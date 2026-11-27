import json, unittest
from unittest.mock import patch
from pathlib import Path
import aion.macro_service as ms

class FarmOptionsTests(unittest.TestCase):
    def parse(self, opts):
        with patch.object(Path, 'is_file', return_value=True), patch.object(Path, 'read_text', return_value=json.dumps({'options': opts})):
            return ms._parse_options()

    def test_stamina_and_radius_from_panel(self):
        o = self.parse({'flight_min_stamina_pct': 55, 'circle_radius_m': 80, 'gather_targets': 'Od,Coriolus'})
        self.assertAlmostEqual(o['flight_min_stamina'], 0.55)
        self.assertEqual(o['radius'], 8000.0)
        self.assertEqual(o['gather_names'], ['Od', 'Coriolus'])

    def test_default_stamina_is_70(self):
        self.assertAlmostEqual(self.parse({})['flight_min_stamina'], 0.70)

    def test_stamina_is_clamped(self):
        self.assertEqual(self.parse({'flight_min_stamina_pct': 150})['flight_min_stamina'], 1.0)
