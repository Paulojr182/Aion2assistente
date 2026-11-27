import json,unittest
from aion.combat_protocol import parse_request
from aion.reader_protocol import parse_request as parse_read_only
from aion.local_pipe import path


class CombatProtocolTests(unittest.TestCase):
    def request(self,**changes):
        return json.dumps({'id':'a'*32,'task':'start',**changes}).encode()
    def test_control_tasks_are_explicit(self):
        for task in ('start','start_gather','start_quests','stop','status','shugo_status',
                     'shugo_select_cards','shugo_redeem','shutdown'):
            self.assertEqual(parse_request(self.request(task=task))['task'],task)
    def test_addresses_paths_and_shell_are_not_accepted(self):
        for field in ('address','pid','dll','script','key','path'):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):parse_request(self.request(**{field:'ignored'}))
    def test_diagnostic_channel_stays_read_only(self):
        with self.assertRaises(ValueError):parse_read_only(self.request())
        with self.assertRaises(ValueError):parse_request(self.request(task='metadata_wide'))
    def test_pipe_namespaces_are_separate(self):
        name='AionRebuildCombat-'+'a'*32
        self.assertTrue(path(name,'combat').endswith(name))
        with self.assertRaises(ValueError):path(name)
        with self.assertRaises(ValueError):path('AionRebuildReadOnly-'+'a'*32,'combat')
    def test_invalid_id_is_rejected(self):
        with self.assertRaises(ValueError):parse_request(self.request(id='../other'))
