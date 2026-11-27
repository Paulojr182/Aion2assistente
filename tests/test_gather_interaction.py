import unittest
from unittest.mock import Mock

from PIL import Image, ImageDraw

from aion.gather_action_template import GatherActionTemplate
from aion.gather_interaction import InteractionUnconfirmed, gather_interaction


class InteractionTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.presses = []

    def pause(self, seconds):
        self.now += seconds

    def press(self, key, **kwargs):
        self.presses.append((key, self.now))

    def run_interaction(self, **signals):
        return gather_interaction(resource='Od', frame=lambda: self.now, press=self.press,
                                  baseline=set(), pause=self.pause, clock=lambda: self.now, **signals)

    def test_panel_remains_active_after_prompt_disappears(self):
        result = self.run_interaction(
            read_receipts=lambda t: {'obteve od'} if t >= 9 else set(),
            action_visible=lambda t: False, target_prompt=lambda t: False,
            panel_active=lambda t: t < 9,
        )
        self.assertTrue(result)
        self.assertEqual(self.presses, [(0x09, 0)])

    def test_next_press_requires_the_verified_resource_after_a_reward(self):
        result = self.run_interaction(
            read_receipts=lambda t: {'obteve od 1'} if t >= .25 else set(),
            action_visible=lambda t: t < 5,
            target_prompt=lambda t: False,
        )
        self.assertTrue(result)
        self.assertEqual(self.presses, [(0x09, 0)])

    def test_persistent_prompt_gets_one_bounded_retry_without_progress(self):
        with self.assertRaises(InteractionUnconfirmed):
            self.run_interaction(read_receipts=lambda t: set(), action_visible=lambda t: True,
                                 target_prompt=lambda t: True)
        self.assertEqual(self.presses, [(0x09, 0), (0x09, 3)])

    def test_repeated_harvest_tracks_distinct_rewards(self):
        result = self.run_interaction(
            read_receipts=lambda t: {'obteve od 1', 'obteve od 2'} if t >= 2 else
                                    {'obteve od 1'} if t >= .25 else set(),
            action_visible=lambda t: t < 2, target_prompt=lambda t: t < 2,
        )
        self.assertTrue(result)
        self.assertEqual(self.presses, [(0x09, 0), (0x09, 1.5)])

    def test_pause_or_combat_takes_priority_over_first_press(self):
        interrupt = Mock(side_effect=RuntimeError('interrompido'))
        with self.assertRaisesRegex(RuntimeError, 'interrompido'):
            self.run_interaction(read_receipts=lambda t: set(), action_visible=lambda t: True,
                                 target_prompt=lambda t: True, check_priority=interrupt)
        self.assertEqual([], self.presses)

    def test_template_detects_translated_prompt_and_rejects_other_text(self):
        tracker = GatherActionTemplate()

        def image_at(x, y, label):
            image = Image.new('L', (800, 450), 10)
            draw = ImageDraw.Draw(image)
            draw.text((x, y), label, fill=250)
            return image

        original = image_at(370, 235, 'F Coletar')
        tracker.learn(original, 393, 240)
        self.assertTrue(tracker.visible(image_at(388, 250, 'F Coletar')))
        self.assertFalse(tracker.visible(image_at(388, 250, 'F Confirmar')))
        self.assertFalse(tracker.visible(image_at(388, 250, '')))


if __name__ == '__main__':
    unittest.main()
