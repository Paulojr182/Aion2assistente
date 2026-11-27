import unittest
from unittest.mock import patch
from validate_flight_sequence import run_sequence


class FlightSequenceTests(unittest.TestCase):
    def test_failed_takeoff_never_sends_movement(self):
        with patch('validate_flight_sequence.takeoff',return_value={'flight_transition_verified':False}), \
             patch('validate_flight_sequence.movement') as movement:
            report=run_sequence('.',1,2)
        movement.assert_not_called()
        self.assertFalse(report['approved_in_game'])

    def test_failed_dry_validation_never_sends_pulse(self):
        with patch('validate_flight_sequence.takeoff',return_value={'flight_transition_verified':True}), \
             patch('validate_flight_sequence.movement',return_value={'ok':False}) as movement:
            report=run_sequence('.',1,2)
        movement.assert_called_once_with('.',1,2,execute=False)
        self.assertFalse(report['approved_in_game'])
