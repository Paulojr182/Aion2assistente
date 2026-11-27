import unittest
from aion.activities import ActivityPolicy, ActivityTarget, ActivityObservation
from aion.core import CombatPolicy, Entity, Observation, Mode


class GeofencePolicyTests(unittest.TestCase):
    def test_activity_policy_filters_targets_outside_radius(self):
        policy = ActivityPolicy('gathering', center=(1000.0, 1000.0, 0.0), radius=500.0)
        policy.start()
        # Inside target: (1200, 1000) -> distance to center = 200 <= 500
        inside = ActivityTarget(identity='in', name='Plant', distance=50.0, interaction_range=130.0,
                                available=True, position=(1200.0, 1000.0, 0.0))
        # Outside target: (2000, 1000) -> distance to center = 1000 > 500
        outside = ActivityTarget(identity='out', name='Plant', distance=50.0, interaction_range=130.0,
                                 available=True, position=(2000.0, 1000.0, 0.0))
        obs = ActivityObservation(session='s1', observed_at=10.0, revision=1, gatherables=(outside,))
        cmd = policy.step(obs, 10.0)
        self.assertIsNone(cmd)
        self.assertIn('Aguardando recursos disponíveis dentro da área', policy.status)

        obs_inside = ActivityObservation(session='s1', observed_at=10.0, revision=2, gatherables=(inside, outside))
        cmd_inside = policy.step(obs_inside, 10.0)
        self.assertIsNotNone(cmd_inside)
        self.assertEqual(cmd_inside.argument, 'in')

    def test_activity_policy_names_whitelist_filtering(self):
        policy = ActivityPolicy('gathering', names=('Coriolus',))
        policy.start()
        target_coriolus = ActivityTarget(identity='c1', name='Coriolus', distance=50.0, interaction_range=130.0)
        target_other = ActivityTarget(identity='o1', name='Od', distance=40.0, interaction_range=130.0)
        obs = ActivityObservation(session='s1', observed_at=10.0, revision=1,
                                  gatherables=(target_other, target_coriolus))
        cmd = policy.step(obs, 10.0)
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd.argument, 'c1')

    def test_combat_policy_filters_mobs_outside_radius(self):
        policy = CombatPolicy(mode=Mode.AUTO_ATTACK, center=(5000.0, 5000.0, 0.0), radius=1000.0)
        policy.start()
        # Inside mob: position (5200, 5000) -> distance to center = 200 <= 1000
        mob_in = Entity(id=1, actor=100, name='Drakan', distance=30.0, hp=100,
                        position=(5200.0, 5000.0, 0.0))
        # Outside mob: position (7000, 5000) -> distance to center = 2000 > 1000
        mob_out = Entity(id=2, actor=200, name='Drakan', distance=20.0, hp=100,
                         position=(7000.0, 5000.0, 0.0))
        obs = Observation(session='s1', observed_at=10.0, entities=(mob_out,), selected=None)
        cmd = policy.step(obs, 10.0)
        self.assertIsNone(cmd)
        self.assertEqual(policy.status, 'Aguardando inimigos próximos')

        obs_in = Observation(session='s1', observed_at=10.0, entities=(mob_in, mob_out), selected=None)
        cmd_in = policy.step(obs_in, 10.0)
        self.assertIsNotNone(cmd_in)
        self.assertEqual(cmd_in.argument, (1, 100))

    def test_combat_policy_names_whitelist_filtering(self):
        policy = CombatPolicy(mode=Mode.AUTO_ATTACK, selected_names=('Guarda Drakan',))
        policy.start()
        mob_allowed = Entity(id=1, actor=100, name='Guarda Drakan', distance=50.0, hp=100)
        mob_ignored = Entity(id=2, actor=200, name='Cão de Guarda', distance=20.0, hp=100)
        obs = Observation(session='s1', observed_at=10.0, entities=(mob_ignored, mob_allowed), selected=None)
        cmd = policy.step(obs, 10.0)
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd.argument, (1, 100))

    def test_parse_options_loads_geofence_and_targets(self):
        import json
        from unittest.mock import patch
        from aion.macro_service import _parse_options

        mock_profile = json.dumps({
            "schema": 1,
            "options": {
                "combat_positions": "1234.5, -6789.0, 50.0",
                "circle_radius_m": 80,
                "combat_targets": "Guarda Drakan, Cão de Guarda",
                "gather_targets": "Coriolus, Od"
            }
        })
        with patch('pathlib.Path.is_file', return_value=True), \
             patch('pathlib.Path.read_text', return_value=mock_profile):
            opts = _parse_options()
            self.assertEqual(opts['center'], (1234.5, -6789.0, 50.0))
            self.assertEqual(opts['radius'], 8000.0)  # 80m * 100
            self.assertEqual(opts['combat_names'], ['Guarda Drakan', 'Cão de Guarda'])
            self.assertEqual(opts['gather_names'], ['Coriolus', 'Od'])

    def test_combat_protocol_supports_scan_targets(self):
        import json
        from aion.combat_protocol import TASKS, parse_request

        self.assertIn('scan_targets', TASKS)
        raw = json.dumps({'id': 'a1b2c3d4e5f60718293a4b5c6d7e8f90', 'task': 'scan_targets'}).encode('utf-8')
        req = parse_request(raw)
        self.assertEqual(req['task'], 'scan_targets')

    def test_macro_service_scan_targets_without_reader(self):
        from aion.macro_service import MacroService

        service = MacroService(lambda p: None)
        res = service.scan_targets()
        self.assertEqual(res, {'monsters': [], 'gatherables': []})






if __name__ == '__main__':
    unittest.main()
