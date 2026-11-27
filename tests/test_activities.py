import unittest
from dataclasses import replace

from aion.activities import ActivityTarget, ActivityObservation, ActivityPolicy, Quest
from aion.core import Command


class ActivitiesTests(unittest.TestCase):
    def setUp(self):
        self.node = ActivityTarget('node:1', 'Minério', 8, 2)
        self.obs = ActivityObservation('session:1', 10., 1, gatherables=(self.node,))
        self.policy = ActivityPolicy('gathering')
        self.policy.start()

    def test_travel_then_gather_requires_new_world_state(self):
        command = self.policy.step(self.obs, 10)
        self.assertEqual(command, Command('navigate', 'node:1'))
        self.policy.acknowledge(command, True, 10.1)
        self.assertIsNone(self.policy.step(self.obs, 10.2))
        arrived = replace(self.obs, observed_at=10.3, revision=2,
                          gatherables=(replace(self.node, distance=1),))
        self.assertEqual(self.policy.step(arrived, 10.3), Command('gather', 'node:1'))

    def test_acknowledgement_does_not_claim_collection(self):
        command = self.policy.step(self.obs, 10)
        self.policy.acknowledge(command, True, 10)
        self.assertIsNone(self.policy.step(replace(self.obs, observed_at=26), 26))
        self.assertFalse(self.policy.running)

    def test_no_duplicate_while_pending(self):
        self.policy.step(self.obs, 10)
        self.assertIsNone(self.policy.step(self.obs, 10.1))

    def test_pending_delivery_timeout(self):
        self.policy.step(self.obs, 10)
        self.assertIsNone(self.policy.step(replace(self.obs, observed_at=26), 26))
        self.assertFalse(self.policy.running)

    def test_disconnected_observations_do_not_disable_action_deadline(self):
        for acknowledged in (False, True):
            with self.subTest(acknowledged=acknowledged):
                policy = ActivityPolicy('gathering')
                policy.start()
                command = policy.step(self.obs, 10)
                if acknowledged:policy.acknowledge(command, True, 10)
                self.assertIsNone(policy.step(replace(self.obs, connected=False), 26))
                self.assertFalse(policy.running)

    def test_quest_counter_regression_is_not_progress(self):
        policy = ActivityPolicy('quests')
        policy.start()
        quest = Quest('q', 'active', replace(self.node, distance=1), 'gather', (5,))
        obs = replace(self.obs, quests=(quest,))
        command = policy.step(obs, 10)
        policy.acknowledge(command, True, 10)
        self.assertIsNone(policy.step(replace(obs, observed_at=11, revision=2,
            quests=(replace(quest, progress=(0,)),)), 11))

    def test_world_conditions_block_actions(self):
        for changes in ({'inventory_full': True}, {'in_combat': True},
                        {'busy': True}, {'connected': False}, {'observed_at': 0}):
            with self.subTest(changes=changes):
                self.assertIsNone(self.policy.step(replace(self.obs, **changes), 10))

    def test_session_change_stops(self):
        self.policy.step(self.obs, 10)
        self.assertIsNone(self.policy.step(replace(self.obs, session='other'), 10))
        self.assertFalse(self.policy.running)

    def test_include_exclude_and_invalid_distance(self):
        for exclude, expected in ((False, True), (True, False)):
            policy = ActivityPolicy('gathering', names=('Minério',), exclude=exclude)
            policy.start()
            self.assertEqual(policy.step(self.obs, 10) is not None, expected)
        bad = replace(self.obs, gatherables=(replace(self.node, distance=float('nan')),))
        self.assertIsNone(self.policy.step(bad, 10))

    def test_quest_accept_objective_and_turn_in(self):
        policy = ActivityPolicy('quests')
        policy.start()
        target = replace(self.node, distance=1)
        for revision, state, operation in ((1, 'available', 'accept_quest'),
                                            (2, 'active', 'gather'),
                                            (3, 'ready', 'turn_in_quest')):
            obs = replace(self.obs, revision=revision, observed_at=10 + revision,
                          quests=(Quest('quest:1', state, target, 'gather'),))
            command = policy.step(obs, 10 + revision)
            self.assertEqual(command, Command(operation, ('quest:1', 'node:1')))
            policy.acknowledge(command, True, 10 + revision)

    def test_unknown_delivery_stops_without_retry(self):
        command = self.policy.step(self.obs, 10)
        self.policy.acknowledge(command, False, 10)
        self.assertIsNone(self.policy.step(self.obs, 10.1))
        self.assertFalse(self.policy.running)

    def test_unrelated_revision_does_not_repeat_gather(self):
        arrived = replace(self.obs, gatherables=(replace(self.node, distance=1),))
        command = self.policy.step(arrived, 10)
        self.policy.acknowledge(command, True, 10)
        changed = replace(arrived, observed_at=11, revision=2, inventory_full=True)
        self.assertIsNone(self.policy.step(changed, 11))
        changed = replace(arrived, observed_at=12, revision=3)
        self.assertIsNone(self.policy.step(changed, 12))
        received = replace(changed, observed_at=13, revision=4,
                           completed_gathers=(('node:1', 1),))
        self.assertEqual(self.policy.step(received, 13).operation, 'gather')

    def test_navigation_requires_approach_to_commanded_target(self):
        command = self.policy.step(self.obs, 10)
        self.policy.acknowledge(command, True, 10)
        farther = replace(self.obs, observed_at=11, revision=2,
                          gatherables=(replace(self.node, distance=9),))
        self.assertIsNone(self.policy.step(farther, 11))
        absent = replace(self.obs, observed_at=12, revision=3, gatherables=())
        self.assertIsNone(self.policy.step(absent, 12))

    def test_completed_receipt_cannot_confirm_a_second_extraction(self):
        obs = replace(self.obs, gatherables=(replace(self.node, distance=1),),
                      completed_gathers=(('node:1', 1),))
        command = self.policy.step(obs, 10)
        self.policy.acknowledge(command, True, 10)
        self.assertIsNone(self.policy.step(replace(obs, observed_at=11, revision=2), 11))

    def test_navigation_keeps_destination_when_another_resource_becomes_closer(self):
        command=self.policy.step(self.obs,10)
        self.policy.acknowledge(command,True,10)
        moved=replace(self.obs,observed_at=11,revision=2,gatherables=(
            replace(self.node,distance=7),ActivityTarget('node:2','Outro',3,2)))
        self.assertEqual(self.policy.step(moved,11),Command('navigate','node:1'))

    def test_navigation_releases_destination_after_arrival(self):
        command=self.policy.step(self.obs,10)
        self.policy.acknowledge(command,True,10)
        arrived=replace(self.obs,observed_at=11,revision=2,
                        gatherables=(replace(self.node,distance=1),))
        self.assertEqual(self.policy.step(arrived,11),Command('gather','node:1'))
        self.assertIsNone(self.policy.navigation_target)

    def test_tiny_repeated_approach_cannot_keep_navigation_alive_forever(self):
        policy=ActivityPolicy('gathering',timeout=5,min_navigation_progress=1)
        policy.start()
        for offset in range(5):
            obs=replace(self.obs,observed_at=10+offset,revision=offset+1,
                gatherables=(replace(self.node,distance=8-offset*.01),))
            command=policy.step(obs,10+offset)
            if command:policy.acknowledge(command,True,10+offset)
        self.assertTrue(policy.running)
        self.assertTrue(policy.check_deadline(15))
        self.assertFalse(policy.running)
        self.assertIn('avanço',policy.status)

    def test_significant_approach_renews_navigation_watchdog(self):
        policy=ActivityPolicy('gathering',timeout=5,min_navigation_progress=1)
        policy.start();command=policy.step(self.obs,10);policy.acknowledge(command,True,10)
        moved=replace(self.obs,observed_at=14,revision=2,
                      gatherables=(replace(self.node,distance=6),))
        command=policy.step(moved,14);policy.acknowledge(command,True,14)
        self.assertFalse(policy.check_deadline(15))
        self.assertTrue(policy.check_deadline(19))

    def test_takeoff_confirms_mode_change_even_when_it_increases_target_distance(self):
        obs=replace(self.obs,flight_mode=1)
        command=self.policy.step(obs,10)
        command=self.policy.prepare_takeoff(command)
        self.assertEqual(command,Command('takeoff','node:1'))
        self.policy.acknowledge(command,True,10)
        airborne=replace(obs,flight_mode=5,observed_at=11,revision=2,
            gatherables=(replace(self.node,distance=12),))
        self.assertEqual(self.policy.step(airborne,11),Command('navigate','node:1'))
        self.assertEqual(self.policy.navigation_progress,('node:1',12,11))

    def test_position_change_without_flight_mode_does_not_confirm_takeoff(self):
        obs=replace(self.obs,flight_mode=1)
        command=self.policy.prepare_takeoff(self.policy.step(obs,10))
        self.policy.acknowledge(command,True,10)
        moved=replace(obs,observed_at=11,revision=2,gatherables=(replace(self.node,distance=6),))
        self.assertIsNone(self.policy.step(moved,11))
        self.assertTrue(self.policy.check_deadline(25))

    def test_unknown_movement_mode_cannot_prepare_takeoff(self):
        command=self.policy.step(self.obs,10)
        with self.assertRaises(RuntimeError):self.policy.prepare_takeoff(command)
