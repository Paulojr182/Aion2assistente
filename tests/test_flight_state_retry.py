import unittest
from contextlib import contextmanager
from unittest.mock import Mock, patch
from aion.macro_reader import MacroReader
from aion.native_player import RegistryChanged, PlayerObservationError

class FlightStateRetryTests(unittest.TestCase):
    def reader(self):
        reader=MacroReader.__new__(MacroReader)
        reader.roots={}
        contexts=[]
        @contextmanager
        def process():
            value=object()
            contexts.append(value)
            yield value
        reader.process=Mock(side_effect=process)
        return reader,contexts

    def test_registry_churn_gets_a_fresh_validated_observation(self):
        reader,contexts=self.reader()
        expected={'session':'same','player_identity':[1,2]}
        with patch('aion.macro_reader.observe_flight_state',side_effect=[RegistryChanged('changed'),expected]) as observe, patch('aion.macro_reader.time.sleep'):
            self.assertIs(reader.flight_state(),expected)
        self.assertEqual(len(contexts),2)
        self.assertIsNot(contexts[0],contexts[1])
        self.assertEqual(observe.call_count,2)

    def test_persistent_churn_fails_after_three_reads(self):
        reader,contexts=self.reader()
        with patch('aion.macro_reader.observe_flight_state',side_effect=RegistryChanged('changed')), patch('aion.macro_reader.time.sleep'),self.assertRaises(RegistryChanged):
            reader.flight_state()
        self.assertEqual(len(contexts),3)

    def test_transient_reflection_change_is_reobserved(self):
        from aion.reflection_fields import ReflectionChanged
        reader,contexts=self.reader()
        expected={'session':'same','player_identity':[1,2]}
        with patch('aion.macro_reader.observe_flight_state',side_effect=[ReflectionChanged('changed'),expected]),patch('aion.macro_reader.time.sleep'):
            self.assertIs(reader.flight_state(),expected)
        self.assertEqual(len(contexts),2)

    def test_other_identity_errors_are_not_retried(self):
        reader,contexts=self.reader()
        with patch('aion.macro_reader.observe_flight_state',side_effect=PlayerObservationError('identity invalid')), self.assertRaises(PlayerObservationError):
            reader.flight_state()
        self.assertEqual(len(contexts),1)

class FlightTelemetryRetryTests(unittest.TestCase):
    def test_telemetry_retries_only_the_read(self):
        from aion.route_nav import RouteNavigator
        nav=RouteNavigator.__new__(RouteNavigator)
        nav.transport=Mock()
        expected={'auto_state':2}
        nav._flight_telemetry_once=Mock(side_effect=[RegistryChanged('changed'),expected])
        with patch('aion.route_nav.time.sleep'):
            self.assertIs(nav.flight_telemetry(),expected)
        nav.transport.auto_move.assert_not_called()
        nav.transport.flight_takeoff.assert_not_called()

if __name__=='__main__':unittest.main()
