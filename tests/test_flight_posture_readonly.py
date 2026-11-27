import ast
import unittest
from pathlib import Path

class FlightPostureDiagnosticTests(unittest.TestCase):
    def test_capture_does_not_call_movement_or_collection_transports(self):
        path=Path(__file__).resolve().parents[1]/'probe_flight_posture.py'
        tree=ast.parse(path.read_text('utf-8'))
        forbidden={'MacroTransport','auto_move','flight_takeoff','flight_movement_pulse',
                   'flight_movement_stream','collect','button_action','SendInput'}
        calls={node.func.attr if isinstance(node.func,ast.Attribute) else node.func.id
               for node in ast.walk(tree) if isinstance(node,ast.Call) and isinstance(node.func,(ast.Attribute,ast.Name))}
        self.assertFalse(calls & forbidden)

    def test_real_reflection_constructor_accepts_diagnostic_budget(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from probe_flight_posture import posture_schema,REFLECTION_BUDGET
        registry=SimpleNamespace(process=Mock(),names=Mock())
        schema=posture_schema(registry)
        self.assertEqual(REFLECTION_BUDGET,2097152)
        self.assertEqual(schema.limit,REFLECTION_BUDGET)
        registry.process.read.assert_not_called()

    def test_capture_waits_for_sustained_manual_flight(self):
        from unittest.mock import Mock,patch
        from probe_flight_posture import wait_manual_flight
        reader=Mock()
        samples=[{'session':'s','player_identity':[1,2],'movement':{'MovementMode':mode}}
                 for mode in (1,3,5,1,5,5,5)]
        reader.flight_state.side_effect=samples
        with patch('probe_flight_posture.time.sleep'):
            self.assertIs(wait_manual_flight(reader),samples[-1])
        self.assertEqual(reader.flight_state.call_count,7)

    def test_observation_change_during_takeoff_is_discarded(self):
        from unittest.mock import Mock,patch
        from probe_flight_posture import wait_manual_flight
        from aion.reflection_fields import ReflectionChanged
        reader=Mock()
        flying={'session':'s','player_identity':[1,2],'movement':{'MovementMode':5}}
        reader.flight_state.side_effect=[ReflectionChanged('changed'),flying,flying,flying]
        with patch('probe_flight_posture.time.sleep'):
            self.assertIs(wait_manual_flight(reader),flying)

    def test_launcher_selects_only_posture_observation(self):
        path=Path(__file__).resolve().parents[1]/'DiagnosticoPosturaVoo.cmd'
        text=path.read_text()
        self.assertIn('probe_flight_posture.py',text)
        self.assertNotIn('probe_gather_routine.py',text)
        self.assertNotIn('--execute',text)

if __name__=='__main__':unittest.main()
