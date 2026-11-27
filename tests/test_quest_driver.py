import unittest
from unittest.mock import Mock

from aion.quest_driver import ARRIVE_STILL_S, TRAVEL_TIMEOUT_S, QuestDriver


class QuestTravelTests(unittest.TestCase):
    def test_missing_position_never_counts_as_arrival(self):
        driver = QuestDriver([1], press=Mock(return_value=True))
        position = (500, 0, 0)
        self.assertEqual(driver.tick(position, False, now=0)[0], 'travel')
        lost_at = ARRIVE_STILL_S + 1
        self.assertEqual(driver.tick(None, False, now=lost_at)[0], 'travel')
        self.assertEqual(driver.tick(position, False, now=lost_at + 1)[0], 'travel')
        self.assertEqual(driver.tick(position, False, now=lost_at + 1 + ARRIVE_STILL_S)[0], 'fight')

    def test_travel_timeout_retries_tracker_selection(self):
        press = Mock(return_value=True)
        driver = QuestDriver([2], press=press)
        driver.tick((0, 0, 0), False, now=0)
        self.assertEqual(driver.tick(None, False, now=TRAVEL_TIMEOUT_S + 1)[0], 'waiting')
        self.assertEqual(driver.tick((500, 0, 0), False, now=TRAVEL_TIMEOUT_S + 4)[0], 'travel')
        self.assertEqual([call.args for call in press.call_args_list], [(2,), (2,)])
