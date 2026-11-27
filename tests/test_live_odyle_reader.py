import json
import unittest
from unittest.mock import Mock, patch

from aion.live_odyle_reader import (
    LiveOdyleReader, ReaderDisconnected, ResourceReadInterrupted, observed_odyle, observed_resources,
)


class LiveOdyleReaderTests(unittest.TestCase):
    def test_prioritizes_active_od_from_same_world_by_distance(self):
        world = {'index': 1, 'serial': 2}

        def row(x, z, *, profession='Od', reachable=True, scope=world):
            return {'profession': profession, 'mastery_requirement_met': reachable,
                    'position': {'position_observed': True, 'world': scope, 'position': (x, 0, z)}}

        report = {
            'player_present': True,
            'player_position': {'position_observed': True, 'world': world, 'position': (0, 0, 0)},
            'targets': [row(50, 400), row(100, 100), row(2, 2, profession='Herbs'),
                        row(3, 3, reachable=False), row(4, 4, scope={'index': 3}), row(5, float('nan'))],
        }
        self.assertEqual(observed_odyle(report), [(100, 0), (50, 0)])

    def test_cached_waypoint_is_not_used_when_reader_reports_no_od(self):
        reader = LiveOdyleReader('reader_session.json', 1)
        reader.session = 'test'
        reader.request = Mock(return_value={'session': 'test', 'game_actions_executed': False, 'points': []})
        self.assertIsNone(reader.nearest(set(), lambda _: True))
        reader.request.assert_called_once_with('gather_odyle')

    def test_partial_read_is_retried_before_returning_selected_resource_data(self):
        reader = LiveOdyleReader('reader_session.json', 1)
        reader.session = 'test'
        reader.request = Mock(side_effect=[ResourceReadInterrupted('299'), {
            'session': 'test', 'game_actions_executed': False, 'resource_names': ['Diamante', 'Coriolus'],
            'resources': [['Diamante', [20, 10, 3], 8, 130, 0, True]],
        }])
        delay = Mock()
        nodes, names = reader.resources(sleep=delay)
        self.assertEqual(reader.request.call_count, 2)
        delay.assert_called_once_with(.3)
        self.assertEqual(names, ('Diamante', 'Coriolus'))
        self.assertEqual(nodes[0].visit_key, (20, 10, 'Diamante'))

    def test_old_reader_node_count_error_is_retried(self):
        reader = LiveOdyleReader('reader_session.json', 1)
        reader.session = 'test'
        request_id = '1' * 32
        error = {'id': request_id, 'ok': False, 'error_type': 'SceneReadError',
                 'error': 'Quantidade de nós alcançáveis diverge da contagem ativa.'}
        success = {'id': request_id, 'ok': True, 'data': {
            'session': 'test', 'game_actions_executed': False, 'resource_names': [], 'resources': [],
        }}
        with patch('aion.live_odyle_reader.PipeAPI') as api, \
                patch('aion.live_odyle_reader.uuid.uuid4', return_value=Mock(hex=request_id)):
            api.return_value.receive.side_effect = [json.dumps(reply).encode() for reply in (error, success)]
            delay = Mock()
            self.assertEqual(reader.resources(sleep=delay), ([], ()))
        delay.assert_called_once_with(.3)

    def test_attack_can_interrupt_a_resource_read_before_the_reply(self):
        reader = LiveOdyleReader('reader_session.json', 1)
        received = False

        def interrupted():
            if received:
                raise RuntimeError('Combate prioritário.')
            return False

        def receive(*args, check, **kwargs):
            nonlocal received
            received = True
            check()

        with patch('aion.live_odyle_reader.PipeAPI') as api:
            api.return_value.receive.side_effect = receive
            with self.assertRaisesRegex(RuntimeError, 'Combate prioritário'):
                reader.resources(cancelled=interrupted)
            api.return_value.k.CloseHandle.assert_called_once()

    def test_native_prompt_must_match_the_current_nodes_key(self):
        reader = LiveOdyleReader('reader_session.json', 1)
        reader.session = 'test'
        response = {'session': 'test', 'game_actions_executed': False, 'prompt_verified': True,
                    'dispatch_eligible': True, 'selection_enabled': True, 'resolved_action': 197,
                    'selected_key': [1, 1234, 0], 'verified_at': 10.0}
        reader.request = Mock(return_value=response)
        check = Mock()
        with patch('aion.live_odyle_reader.time.monotonic', return_value=10.25):
            self.assertTrue(reader.confirm_prompt((1, 1234, 0), check=check))
            self.assertFalse(reader.confirm_prompt((1, 1235, 0), check=check))
        with patch('aion.live_odyle_reader.time.monotonic', return_value=12):
            self.assertFalse(reader.confirm_prompt((1, 1234, 0), check=check))

    def test_live_resources_keep_distinct_names_and_exclude_other_worlds(self):
        world = {'index': 1, 'serial': 2}
        report = {
            'player_present': True,
            'player_position': {'position_observed': True, 'world': world, 'position': (0, 0, 0)},
            'targets': [
                {'profession': 'Collect', 'source': {'name': name}, 'mastery_requirement_met': available,
                 'interaction_range_engine_units': 130,
                 'position': {'position_observed': True, 'world': scope, 'position': (distance, 0, 0)}}
                for name, available, scope, distance in (
                    ('Gather_Gemstone_lv1_Rare_002_f', True, world, 20),
                    ('Gather_Source_Food_l_lv1_01', False, world, 10),
                    ('Inina', True, {'index': 3}, 2),
                )
            ],
        }
        self.assertEqual([(row[0], row[-1]) for row in observed_resources(report)],
                         [('Coriolus', False), ('Diamante', True)])

    def test_closed_file_does_not_connect_to_arbitrary_channel(self):
        reader = LiveOdyleReader('does-not-exist-reader_session.json', 1)
        with self.assertRaisesRegex(ReaderDisconnected, 'sessao ativa'):
            reader.connect()

    def test_expired_session_is_rejected_before_opening_pipe(self):
        from datetime import datetime, timedelta, timezone
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            manifest = Path(directory) / 'reader_session.json'
            manifest.write_text(json.dumps({
                'read_only': True, 'pipe_name': 'AionRebuildReadOnly-' + 'a' * 32,
                'started_utc': (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat(),
                'max_lifetime_seconds': 1800,
            }), encoding='utf-8')
            reader = LiveOdyleReader(manifest, 1)
            reader.request = Mock()
            with self.assertRaises(ReaderDisconnected):
                reader.connect()
            reader.request.assert_not_called()

    def test_fresh_manifest_checks_game_pid_before_accepting_session(self):
        from datetime import datetime, timezone
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            manifest = Path(directory) / 'reader_session.json'
            manifest.write_text(json.dumps({
                'read_only': True, 'pipe_name': 'AionRebuildReadOnly-' + 'a' * 32,
                'started_utc': datetime.now(timezone.utc).isoformat(),
                'max_lifetime_seconds': 1800,
            }), encoding='utf-8')
            reader = LiveOdyleReader(manifest, 4242)
            reader.request = Mock(return_value={'game_pid': 4242, 'attacks': False, 'session': 'ok', 'odyle_budget_per_request': True})
            reader.connect()
            self.assertEqual(reader.session, 'ok')
            reader.request.assert_called_once_with('status')

    def test_odyle_queries_use_independent_bounded_reads(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from aion.activity_readback import observe_odyle_bounded

        owner = SimpleNamespace(pid=1, session='same', used=128 * 1024 * 1024)
        observer = Mock()
        scans = [SimpleNamespace(session='same', used=100), SimpleNamespace(session='same', used=140)]
        with patch('aion.native_memory.ReadOnlyProcess') as process:
            process.side_effect = [MagicMock(__enter__=Mock(return_value=scan)) for scan in scans]
            for scan in scans:
                result, used = observe_odyle_bounded(observer, owner, 'game.exe', ())
                self.assertIs(result, observer.observe.return_value)
                self.assertEqual(used, scan.used)
            self.assertEqual(process.call_count, 2)
            process.assert_called_with(1, 'game.exe', max_bytes=32 * 1024 * 1024)
        self.assertEqual(owner.used, 128 * 1024 * 1024)
