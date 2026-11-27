import random
import unittest

from aion.gather_policy import DEFAULTS, GatherPolicy, load_policy


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class GatherPolicyTest(unittest.TestCase):
    def make(self, **overrides):
        clock = Clock()
        settings = dict(DEFAULTS, **overrides)
        return GatherPolicy(settings, clock=clock, rng=random.Random(1)), clock

    def test_load_policy_clamps_and_orders_interval(self):
        p = load_policy({'gather_policy': {'interval_min_s': 5, 'interval_max_s': 2, 'drop_after': 999,
                                           'fight_back': False, 'travel_max_s': 'x'}})
        self.assertEqual(p['interval_max_s'], 5)
        self.assertEqual(p['drop_after'], 20)
        self.assertFalse(p['fight_back'])
        self.assertEqual(p['travel_max_s'], DEFAULTS['travel_max_s'])

    def test_load_policy_defaults_without_options(self):
        self.assertEqual(load_policy({}), load_policy({'gather_policy': None}))

    def test_interval_within_bounds(self):
        policy, _ = self.make(interval_min_s=1.5, interval_max_s=3)
        for _ in range(50):
            self.assertTrue(1.5 <= policy.interval() <= 3)

    def test_break_schedule_with_variation(self):
        policy, clock = self.make(break_every_s=3600, break_every_vary_s=60, break_for_s=600, break_for_vary_s=60)
        self.assertFalse(policy.break_due())
        clock.now += 3540 - 1
        self.assertFalse(policy.break_due())
        clock.now += 122
        self.assertTrue(policy.break_due())
        self.assertTrue(540 <= policy.break_duration() <= 660)
        policy.break_finished()
        self.assertFalse(policy.break_due())
        self.assertEqual(policy.breaks_taken, 1)

    def test_breaks_disabled(self):
        policy, clock = self.make(break_enabled=False)
        clock.now += 10 ** 6
        self.assertFalse(policy.break_due())

    def test_fail_limit_triggers_and_resets(self):
        policy, _ = self.make(fail_limit=3)
        self.assertFalse(policy.failure())
        self.assertFalse(policy.failure())
        self.assertTrue(policy.failure())
        self.assertFalse(policy.failure())
        policy.success()
        self.assertEqual(policy.consecutive_failures, 0)

    def test_stall_detection(self):
        policy, clock = self.make(stall_after_s=900)
        clock.now += 899
        self.assertFalse(policy.stalled())
        clock.now += 2
        self.assertTrue(policy.stalled())
        policy.success()
        self.assertFalse(policy.stalled())

    def test_summary(self):
        policy, clock = self.make()
        clock.now += 600
        text = policy.summary({'spots': 4, 'presses': 9, 'fights': 1})
        self.assertIn('10 min', text)
        self.assertIn('4 ponto', text)


if __name__ == '__main__':
    unittest.main()
