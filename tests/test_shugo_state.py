import unittest
from unittest.mock import Mock

from PIL import Image

from aion.shugo_state import (
    await_shugo_exit, confirm_reward_selection, confirm_shugo_exit, festival_stage, next_festival_task,
    read_reward_cards, select_reward_cards,
)
from aion.shugo_schedule import enter_merchants_event
from aion.shugo_result import open_merchants_rewards


class ShugoStateTests(unittest.TestCase):
    def test_watcher_runs_one_entry_then_only_the_matching_result(self):
        available = {'stage': 'schedule', 'merchants_card': {'entry_available': True}}
        result = {'stage': 'event_result', 'merchants_result': True}
        self.assertEqual(next_festival_task(available, entry_sent=False), 'shugo_enter')
        self.assertIsNone(next_festival_task(available, entry_sent=True))
        arena = {'stage': 'closed', 'arena_panel': 'active'}
        self.assertEqual(next_festival_task(arena, entry_sent=True), 'shugo_start_combat')
        self.assertIsNone(next_festival_task(arena, entry_sent=False))
        self.assertIsNone(next_festival_task({**arena, 'arena_panel': 'waiting'}, entry_sent=True))
        self.assertIsNone(next_festival_task({**arena, 'combat_running': True}, entry_sent=True))
        self.assertIsNone(next_festival_task({**result, 'combat_running': True}, entry_sent=True))
        self.assertIsNone(next_festival_task(result, entry_sent=False))
        self.assertEqual(next_festival_task(result, entry_sent=True), 'shugo_finish')
        self.assertIsNone(next_festival_task({**result, 'merchants_result': False}, entry_sent=True))

    def test_waits_for_verified_exit_after_cards_and_never_presses_earlier(self):
        popup = {'stage': 'unverified_confirmation', 'confirmation': 'confirm_exit'}
        press = Mock()
        observe = Mock(side_effect=[self.picks(0, 2, 4), {'stage': 'closed'}, popup, popup,
                                    {'stage': 'player_absent'}])
        self.assertTrue(await_shugo_exit(observe, press, sleep=Mock()))
        press.assert_called_once()
        press.reset_mock()
        with self.assertRaisesRegex(RuntimeError, 'não é'):
            await_shugo_exit(lambda: {**popup, 'confirmation': 'confirm_entry'}, press, sleep=Mock())
        press.assert_not_called()

    def test_opens_cards_only_from_the_merchants_result(self):
        result = {'stage': 'event_result', 'merchants_result': True}
        press = Mock()
        self.assertTrue(open_merchants_rewards(Mock(side_effect=[result, self.picks()]),
                                               press, sleep=Mock()))
        press.assert_called_once()
        press.reset_mock()
        with self.assertRaisesRegex(RuntimeError, 'não está confirmado'):
            open_merchants_rewards(lambda: {**result, 'merchants_result': False}, press)
        press.assert_not_called()

    def test_exit_sends_one_key_and_verifies_popup_closed(self):
        popup = {'stage': 'unverified_confirmation', 'confirmation': 'confirm_exit'}
        press = Mock()
        self.assertTrue(confirm_shugo_exit(Mock(side_effect=[popup, popup, {'stage': 'closed'}]),
                                          press, sleep=Mock()))
        press.assert_called_once()
        press.reset_mock()
        with self.assertRaisesRegex(RuntimeError, 'saída'):
            confirm_shugo_exit(lambda: {**popup, 'confirmation': 'confirm_rewards'}, press)
        press.assert_not_called()

    def test_enters_only_after_card_and_teleport_are_confirmed(self):
        card = {'center': (100, 200), 'selected': False, 'entry_available': True}
        schedule = {'stage': 'schedule', 'merchants_card': card}
        selected = {'stage': 'schedule', 'merchants_card': {**card, 'selected': True}}
        click, press = Mock(return_value=True), Mock()
        observe = Mock(side_effect=[schedule, selected, {'confirmation': 'confirm_entry'}])
        self.assertTrue(enter_merchants_event(observe, click, press, sleep=Mock()))
        click.assert_called_once_with(100, 200)
        self.assertEqual(press.call_count, 2)
        press.reset_mock()
        with self.assertRaisesRegex(RuntimeError, 'disponível'):
            enter_merchants_event(lambda: {'stage': 'schedule', 'merchants_card': {
                **card, 'entry_available': False}}, click, press)
        press.assert_not_called()

    @staticmethod
    def picks(*selected):
        return {'stage': 'reward_cards', 'cards': [
            {'center': (i * 200, 450), 'selected': i in selected} for i in range(5)
        ]}

    def test_clicks_three_cards_only_after_each_selection_is_detected(self):
        observe = Mock(side_effect=[self.picks(), self.picks(0), self.picks(0, 2), self.picks(0, 2, 4)])
        click = Mock(return_value=True)
        self.assertEqual(select_reward_cards(observe, click, sleep=Mock()), (1, 3, 5))
        self.assertEqual([call.args for call in click.call_args_list], [(0, 450), (400, 450), (800, 450)])

    def test_preserves_existing_selections_and_does_not_retry_failed_click(self):
        observe = Mock(return_value=self.picks(1))
        click = Mock(return_value=True)
        with self.assertRaisesRegex(RuntimeError, 'confirmou'):
            select_reward_cards(observe, click, sleep=Mock())
        click.assert_called_once_with(0, 450)

    def test_reward_confirmation_requires_the_matching_popup(self):
        cards = self.picks(0, 2, 4)
        popup = {'stage': 'unverified_confirmation', 'confirmation': 'confirm_rewards',
                 'visible': ('MonsterCube_Reward', 'MsgBox')}
        observe = Mock(side_effect=[cards, popup, cards])
        press = Mock()
        self.assertTrue(confirm_reward_selection(observe, press, sleep=Mock()))
        self.assertEqual(press.call_count, 2)
        observe = Mock(side_effect=[cards, {**popup, 'confirmation': 'confirm_exit'}])
        press.reset_mock()
        with self.assertRaisesRegex(RuntimeError, 'diferente'):
            confirm_reward_selection(observe, press, sleep=Mock())
        press.assert_called_once()

    def test_distinguishes_schedule_result_and_cards(self):
        self.assertEqual(festival_stage(['FieldEvent']), 'schedule')
        self.assertEqual(festival_stage(['EventRank']), 'event_result')
        self.assertEqual(festival_stage(['MonsterCube_Reward']), 'reward_cards')

    def test_never_classifies_a_generic_popup_as_a_confirmed_reward(self):
        self.assertEqual(festival_stage(['MonsterCube_Reward', 'MsgBox']), 'unverified_confirmation')
        self.assertEqual(festival_stage(['MsgBox']), 'unverified_confirmation')
        self.assertEqual(festival_stage(['MonsterCube_Reward', 'EventRank']), 'ambiguous')
        self.assertEqual(festival_stage([]), 'closed')

    def test_reward_cards_keep_selection_order(self):
        frame = Image.new('RGB', (1450, 850), (12, 14, 20))
        centers = (200, 460, 720, 980, 1240)
        for center in centers:
            frame.paste((200, 180, 120), (center - 110, 270, center + 110, 273))
        for center in centers[::2]:
            frame.paste((10, 235, 250), (center + 73, 313, center + 83, 330))
        cards = read_reward_cards(frame)
        self.assertEqual([card['selected'] for card in cards], [True, False, True, False, True])
        self.assertEqual([card['center'][0] for card in cards], [x - 1 for x in centers])
        completed = frame.copy()
        completed.paste((235, 45, 55), (630, 209, 810, 220))
        self.assertIsNone(read_reward_cards(completed))
        frame.paste((0, 0, 0), (0, 0, 1450, 310))
        self.assertIsNone(read_reward_cards(frame))
