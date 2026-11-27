import unittest
from unittest.mock import Mock, patch

from aion.macro_service import MacroService


class ShugoCombatTests(unittest.TestCase):
    def setUp(self):
        self.service = MacroService(Mock())
        self.service.backend = Mock()
        self.observe = self.service.backend.reader.shugo_state
        self.observe.return_value = {'stage': 'closed', 'arena_panel': 'active'}
        clock = patch('aion.macro_service.time.monotonic', return_value=100.0)
        self.now = clock.start()
        self.addCleanup(clock.stop)

    def test_combat_requires_verified_entry_and_active_arena(self):
        self.assertFalse(self.service.shugo_start_combat()['combat_started'])
        self.service._shugo_entry_deadline = 200.0
        self.observe.return_value = {'stage': 'closed', 'arena_panel': 'waiting'}
        self.assertFalse(self.service.shugo_start_combat()['combat_started'])
        self.observe.return_value['arena_panel'] = 'active'
        self.assertTrue(self.service.shugo_start_combat()['combat_started'])

    def test_result_requests_stop_before_reported_combat_has_stopped(self):
        self.service._shugo_entry_deadline = 200.0
        self.service.shugo_start_combat()
        self.service.update(running=True)
        self.observe.return_value = {'stage': 'event_result', 'merchants_result': True}
        self.assertTrue(self.service.shugo_status()['combat_running'])
        self.assertFalse(self.service.desired.is_set())
        self.service.update(running=False)
        self.assertFalse(self.service.shugo_status()['combat_running'])

    def test_failed_read_stops_and_expired_lease_cannot_be_renewed(self):
        self.service._shugo_entry_deadline = 200.0
        self.service.shugo_start_combat()
        self.observe.side_effect = OSError('Arena capture unavailable')
        with self.assertRaises(OSError):
            self.service.shugo_status()
        self.assertFalse(self.service.desired.is_set())
        self.observe.side_effect = None
        self.service.shugo_start_combat()
        self.now.return_value = 104.0
        self.assertFalse(self.service.shugo_status()['combat_running'])
