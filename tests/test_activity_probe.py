import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import probe_activity_schema as probe


class ActivityProbeTests(unittest.TestCase):
    def test_access_denied_is_structured_failure(self):
        output=io.StringIO()
        with patch.object(probe,'main',side_effect=PermissionError(5,'access denied')), \
             patch('sys.stdout',output):
            self.assertEqual(probe.entrypoint(),1)
        result=json.loads(output.getvalue())
        self.assertFalse(result['ok'])
        self.assertFalse(result['game_actions_executed'])
        self.assertEqual(result['errno'],5)

    def test_missing_metadata_does_not_report_success(self):
        output=io.StringIO()
        context=Mock()
        context.__enter__=Mock(return_value=SimpleNamespace(session='test',used=100))
        context.__exit__=Mock(return_value=False)
        with patch('sys.argv',['probe_activity_schema.py','--pid','1']), \
             patch('sys.stdout',output), patch.object(probe,'ReadOnlyProcess',return_value=context), \
             patch.object(probe,'recover_observation',return_value=(None,{'profile_error':'missing'})):
            self.assertEqual(probe.entrypoint(),2)
        result=json.loads(output.getvalue())
        self.assertFalse(result['ok'])
        self.assertTrue(result['finished'])
        self.assertEqual(result['stage'],'metadata_unavailable')
