import unittest
from dataclasses import replace
from aion.gather_receipt import GatherEvidence, GatherOutcome, GatherReceipt


class GatherReceiptTests(unittest.TestCase):
    def setUp(self):
        self.before = GatherEvidence('session:1', 'resource:1', 10,
                                     ((123, 5),), True, None, False, False)
        self.receipt = GatherReceipt(self.before)
        self.progress = replace(self.before, observed_at=11, interaction_owner='resource:1',
                                progress_visible=True, interaction_active=True)

    def test_requires_owned_progress_then_finished_extraction_and_item_gain(self):
        self.assertEqual(self.receipt.observe(self.progress), GatherOutcome.WAITING)
        after = replace(self.before, observed_at=12, inventory=((123, 6),))
        self.assertEqual(self.receipt.observe(after), GatherOutcome.SUCCESS)

    def test_inventory_gain_alone_never_confirms_gather(self):
        after = replace(self.before, observed_at=12, inventory=((123, 6),))
        self.assertEqual(self.receipt.observe(after, expired=True), GatherOutcome.UNCONFIRMED)

    def test_owned_progress_without_items_is_unconfirmed(self):
        self.receipt.observe(self.progress)
        self.assertEqual(self.receipt.observe(replace(self.before, observed_at=12), expired=True),
                         GatherOutcome.UNCONFIRMED)

    def test_foreign_interaction_cannot_confirm_collection(self):
        other = replace(self.progress, interaction_owner='resource:2')
        self.assertEqual(self.receipt.observe(other), GatherOutcome.OTHER_INTERACTION)

    def test_session_change_invalidates_receipt(self):
        self.assertEqual(self.receipt.observe(replace(self.progress, session='session:2')),
                         GatherOutcome.WRONG_SESSION)

    def test_old_and_unstable_inventory_wait(self):
        self.assertEqual(self.receipt.observe(self.before), GatherOutcome.WAITING)
        self.receipt.observe(self.progress)
        after = replace(self.before, observed_at=12, inventory=((123, 6),), inventory_stable=False)
        self.assertEqual(self.receipt.observe(after), GatherOutcome.WAITING)

    def test_result_is_terminal(self):
        self.receipt.observe(self.progress)
        after = replace(self.before, observed_at=12, inventory=((456, 1),))
        self.assertEqual(self.receipt.observe(after), GatherOutcome.SUCCESS)
        self.assertEqual(self.receipt.observe(replace(after, session='other')), GatherOutcome.SUCCESS)

    def test_rejects_ambiguous_inventory(self):
        with self.assertRaises(ValueError):
            GatherReceipt(replace(self.before, inventory=((123, 5), (123, 6))))

    def test_baseline_cannot_reuse_an_existing_progress_or_interaction(self):
        for changes in ({'progress_visible': True}, {'interaction_owner': 'resource:1'},
                        {'interaction_active': True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                GatherReceipt(replace(self.before, **changes))

    def test_flags_must_be_observed_booleans(self):
        for field in ('inventory_stable', 'progress_visible', 'interaction_active'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.receipt.observe(replace(self.progress, **{field: 1}))

    def test_expired_duplicate_sample_is_terminal(self):
        self.assertEqual(self.receipt.observe(self.before, expired=True), GatherOutcome.UNCONFIRMED)
