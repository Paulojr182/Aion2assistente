import unittest
from unittest.mock import Mock
from aion.macro_service import parse_combo
from aion.macro_loop import MacroLoop, MacroSnapshot, MacroTarget

def snap(t):
    return MacroSnapshot(scope='s', captured_at=t, player_health=100, player_maximum=100, macro_active=False,
                         target=MacroTarget((1, 1), 50, 100, True, 'Mob'), player_identity=(1, 2))

class ComboTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_combo('1:0.8, 3:1.2,2, 9:1, x'), ((1, 0.8), (3, 1.2), (2, 1.0)))
        self.assertEqual(parse_combo(''), ())

    def test_macro_mode_unchanged_when_no_combo(self):
        b = Mock(); b.ensure_macro.return_value = True
        loop = MacroLoop(b)
        loop.step(snap(10.0), running=True, now=10.0)
        b.ensure_macro.assert_called_once(); b.skill_press.assert_not_called()

    def test_combo_presses_in_order_with_waits(self):
        b = Mock(); loop = MacroLoop(b); loop.combo = ((1, 1.0), (3, 0.5))
        for t in (10.0, 10.2, 11.0, 11.5, 12.0):
            loop.step(snap(t), running=True, now=t)
        self.assertEqual([c.args[1] for c in b.skill_press.call_args_list], [1, 3, 1])
        b.ensure_macro.assert_not_called()
