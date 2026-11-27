import ctypes as C
import struct
import unittest
from aion.constant_blob import ConstantBlob, BlobError
from aion.quest_records import read_quest_records, QuestRecordsError
from aion.native_u32_table import enumerate_u32_rows, lookup_u32_row, TableReadError
from aion.native_gather_sources import (
    PROFESSIONS, gather_profession, gather_mastery_requirement
)
from aion.native_gather_progress import (
    GatherProgressFrame, GatherResultTracker, active_interactions, gather_progress_result
)
from aion.activities import ActivityPolicy
from aion.activity_adapter import (
    ActivityAdapter, ActivityRevisionTracker, WorldFrame, build_gather_targets, planar_direction
)
from aion.native_movement import MovementPacket, make_movement_packet
from aion.reflection_fields import ReflectionError


class ZeroTerminatedBytesTests(unittest.TestCase):
    def test_raw_bytes_do_not_require_unicode_and_preserve_stream_position(self):
        self.assertEqual(ConstantBlob(b'\x02\x00c\xffabc\0l\x07.').decode(),
                         [{'bytes_type': 'c', 'hex': 'ff616263'}, 7])

    def test_empty_and_unterminated_byte_strings(self):
        self.assertEqual(ConstantBlob(b'\x01\x00c\0.').decode(), [{'bytes_type': 'c', 'hex': ''}])
        with self.assertRaises(BlobError):ConstantBlob(b'\x01\x00cabc').decode()


class Memory:
    def __init__(self):
        self.data = {}

    def put(self, address, raw):
        self.data.update((address+i, value) for i, value in enumerate(raw))

    def read(self, address, size):
        return bytes(self.data[address+i] for i in range(size))


class BlobTests(unittest.TestCase):
    def test_nested_previous_and_integer(self):
        raw = b'\x03\x00T\x02l\x81\x01pua\x00q\x02.'
        self.assertEqual(ConstantBlob(raw).decode(), [
            {'container': 'T', 'items': [129, 129]}, 'a', -2])

    def test_module_code_metadata_is_not_executable(self):
        value = ConstantBlob(b'\x01\x00K\x00.').decode()[0]
        self.assertTrue(value['code_metadata'])
        self.assertEqual(value['name'], '<module>')

    def test_truncation_and_unknown_tags_rejected(self):
        for raw in (b'\x01\x00uunterminated', b'\x01\x00?'):
            with self.subTest(raw=raw), self.assertRaises(BlobError):
                ConstantBlob(raw).decode()

    def test_container_budget_is_bounded(self):
        with self.assertRaises(BlobError):
            ConstantBlob(b'\x01\x00T\xff\x7f', max_items=20).decode()


class QuestReaderTests(unittest.TestCase):
    def setUp(self):
        self.mem = Memory()
        self.system, self.session, self.nodes, self.record = 0x100000, 0x200000, 0x300000, 0x400000
        self.header = bytearray(128)
        struct.pack_into('<Q', self.header, 32, self.session)
        struct.pack_into('<Qi', self.header, 48, self.nodes, 1)
        struct.pack_into('<i', self.header, 104, 0)
        struct.pack_into('<i', self.header, 120, 1)
        self.mem.put(self.system, self.header)
        node = bytearray(32)
        struct.pack_into('<I', node, 0, 8)
        struct.pack_into('<QQi', node, 8, self.record, 0x500000, -1)
        self.mem.put(self.nodes, node)
        self.raw = bytearray(72)
        self.raw[8] = 2
        struct.pack_into('<i', self.raw, 40, 1)
        struct.pack_into('<Qi', self.raw, 48, 0x600000, 2)
        self.mem.put(self.record, self.raw)
        self.mem.put(0x600000, struct.pack('<II', 3, 7))

    def read(self, **kwargs):
        return read_quest_records(self.mem.read, self.system, self.session, **kwargs)

    def test_real_layout_fixture_reads_progress(self):
        rows = self.read()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].index_key, rows[0].state_byte, rows[0].stage_index,
                          rows[0].progress), (8, 2, 1, (3, 7)))

    def test_wrong_session_rejected(self):
        with self.assertRaises(QuestRecordsError):
            read_quest_records(self.mem.read, self.system, self.session+8)

    def test_cyclic_chain_rejected(self):
        self.mem.put(self.nodes+24, struct.pack('<i', 0))
        with self.assertRaises(QuestRecordsError):
            self.read()

    def test_objective_limit_rejected(self):
        with self.assertRaises(QuestRecordsError):
            self.read(max_objectives=1)

    def test_reverification_rejects_changed_record(self):
        calls = 0
        def unstable(address, size):
            nonlocal calls
            raw = self.mem.read(address, size)
            if address == self.record:
                calls += 1
                if calls > 1:
                    return bytes([raw[0] ^ 1])+raw[1:]
            return raw
        with self.assertRaises(QuestRecordsError):
            read_quest_records(unstable, self.system, self.session)

    def test_definition_container_resolves_quest_and_step_ids(self):
        self.mem.put(self.record+64, struct.pack('<Q', 0x700000))
        self.mem.put(0x700000, struct.pack('<IIQi', 1902010, 0, 0x800000, 2))
        self.mem.put(0x800000+16, struct.pack('<QQ', 0x900000, 0x900010))
        self.mem.put(0x900000, struct.pack('<I', 19020102))
        row = self.read()[0]
        self.assertEqual((row.definition_id, row.step_id), (1902010, 19020102))

    def test_stage_index_out_of_definition_bounds_rejected(self):
        self.mem.put(self.record+64, struct.pack('<Q', 0x700000))
        self.mem.put(0x700000, struct.pack('<IIQi', 1902010, 0, 0x800000, 1))
        with self.assertRaises(QuestRecordsError):
            self.read()


class TableReaderTests(unittest.TestCase):
    def setUp(self):
        self.mem = Memory()
        self.root, self.vtable = 0x100000, 0x200000
        self.mem.put(self.root, struct.pack('<Q', self.vtable))
        header = bytearray(92)
        struct.pack_into('<Qii', header, 0, 0x300000, 1, 1)
        struct.pack_into('<Qi', header, 16, 0x400000, 1)
        struct.pack_into('<i', header, 72, 0)
        struct.pack_into('<i', header, 88, 1)
        self.mem.put(self.root+96, header)
        self.mem.put(0x400000, struct.pack('<Iiii', 123, 0, -1, 0))
        self.mem.put(0x300000, struct.pack('<QQ', 0x500000, 0x600000))
        self.mem.put(0x500008, struct.pack('<I', 123))

    def test_lookup_confirms_row_and_shared_control(self):
        self.assertEqual(lookup_u32_row(self.mem.read, self.root, 123, expected_vtable=self.vtable),
                         (0x500000, 0x600000))

    def test_absent_key_is_not_synthesized(self):
        self.assertIsNone(lookup_u32_row(self.mem.read, self.root, 124, expected_vtable=self.vtable))

    def test_wrong_vtable_rejected(self):
        with self.assertRaises(TableReadError):
            lookup_u32_row(self.mem.read, self.root, 123, expected_vtable=self.vtable+8)

    def test_value_index_outside_array_rejected(self):
        self.mem.put(0x400004, struct.pack('<i', 1))
        with self.assertRaises(TableReadError):
            lookup_u32_row(self.mem.read, self.root, 123, expected_vtable=self.vtable)

    def test_enumerate_confirms_each_row_via_lookup(self):
        self.assertEqual(enumerate_u32_rows(self.mem.read, self.root, expected_vtable=self.vtable),
                         ((123, 0x500000, 0x600000),))

    def test_enumerate_rejects_row_key_mismatch(self):
        self.mem.put(0x500008, struct.pack('<I', 124))
        with self.assertRaises(TableReadError):
            enumerate_u32_rows(self.mem.read, self.root, expected_vtable=self.vtable)


class MovementPacketTests(unittest.TestCase):
    def fixture(self):
        objects = {name: {'address': 0x10000+i*0x1000, 'index': i, 'serial': 10+i, 'class_size': 1048}
                   for i, name in enumerate(('pawn', 'controller', 'component', 'input_target', 'action'), 1)}
        binding = {'binding_address': 0x30000, 'shared_address': 0x40000, 'delegate_address': 0x50000,
                   'event': 1, 'action_id': 66, 'delegate_event': 1, 'method_rva': 1000, 'callback_rva': 2000,
                   'target_index': 4, 'target_serial': 14, 'native_code_validated': True}
        bindings = {'player_present': True, 'action_name': 'Action',
                    'frame_scope': {'session': 'test:1', 'roots': {
                        'name_pool_rva': 100, 'registry_rva': 200, 'global_weak_rva': 300},
                        'pawn_controller_offset': 600, 'controller_input_offset': 700,
                        'controller_component_offset': 800},
                    'frame_objects': objects, 'bindings': [binding]}
        profile = {'session': 'test:1',
                   'function': {'address': 0x70000, 'index': 21278, 'serial': 0},
                   'owner_class': {'address': 0x80000, 'index': 21000, 'serial': 0},
                   'thunk_rva': 112507232, 'movement_rva': 112521856}
        return bindings, profile

    def test_movement_packet_abi_and_defaults(self):
        self.assertEqual(C.sizeof(MovementPacket), 912)
        bindings, profile = self.fixture()
        packet = make_movement_packet(bindings, profile, session='test:1')
        self.assertEqual((packet.mode, packet.execute, packet.duration_ms), (8, 0, 100))
        self.assertEqual((packet.thunk_rva, packet.movement_rva), (112507232, 112521856))

    def test_movement_direction_and_duration_bounds(self):
        bindings, profile = self.fixture()
        packet = make_movement_packet(bindings, profile, session='test:1',
                                      direction=(0.6, 0.8, 0.0), duration_ms=120, execute=True)
        self.assertEqual(packet.execute, 1)
        for bad_dir in ((0.0, 0.0, 0.0), (0.6, 0.8, 0.1), (0.8, 0.8, 0.0), (1.0, 0.0)):
            with self.subTest(direction=bad_dir), self.assertRaises(ReflectionError):
                make_movement_packet(bindings, profile, session='test:1',
                                     direction=bad_dir, execute=True)
        for bad_dur in (15, 1501, True):
            with self.subTest(duration=bad_dur), self.assertRaises(ReflectionError):
                make_movement_packet(bindings, profile, session='test:1', duration_ms=bad_dur)


class GatherSourcesTests(unittest.TestCase):
    def test_gather_profession_mapping_and_invalid_type(self):
        for raw, (symbol, expected) in PROFESSIONS.items():
            source = {'source_type': {'declaration': 'EGatherSourceType',
                                      'raw': raw, 'symbol': 'EGatherSourceType::'+symbol}}
            self.assertEqual(gather_profession(source), expected)
        with self.assertRaises(TableReadError):
            gather_profession({'source_type': {'declaration': 'EGatherSourceType',
                                               'raw': 99, 'symbol': 'EGatherSourceType::Max'}})

    def test_gather_mastery_requirement_checks(self):
        source = {'mastery_level': 10}
        self.assertTrue(gather_mastery_requirement(source, {'stage': 'mastery_observed', 'level': 10}))
        self.assertFalse(gather_mastery_requirement(source, {'stage': 'mastery_observed', 'level': 9}))
        self.assertIsNone(gather_mastery_requirement(source, {'stage': 'level_uninitialized', 'level': 0}))
        with self.assertRaises(TableReadError):
            gather_mastery_requirement({'mastery_level': -1}, {'stage': 'mastery_observed', 'level': 1})


class GatherProgressTests(unittest.TestCase):
    def test_tracker_rejects_unowned_progress_and_cross_session_completion(self):
        tracker = GatherResultTracker(1080001, 'node:1')
        visible = GatherProgressFrame('s:1', 'progress_visible', 1080001, False, False, False)
        with self.assertRaises(ReflectionError):tracker.observe([], visible)
        actions = [{'target': 'node:1', 'client_started': True, 'client_ended': False,
                    'object_index': 10, 'serial_number': 20}]
        tracker = GatherResultTracker(1080001, 'node:1')
        tracker.observe(actions, visible)
        with self.assertRaises(ReflectionError):
            tracker.observe(actions, GatherProgressFrame('s:2', 'progress_visible',1080001,True,True,False))

    def test_gather_progress_result_states_and_conflicts(self):
        self.assertIsNone(gather_progress_result('progress_hidden', None, None, None, None))
        self.assertIsNone(gather_progress_result('progress_visible', 1080001, False, False, False))
        self.assertEqual(gather_progress_result('progress_visible', 1080001, True, True, False), 'success')
        self.assertEqual(gather_progress_result('progress_visible', 1080001, True, False, True), 'failure')
        with self.assertRaises(ReflectionError):
            gather_progress_result('progress_visible', 1080001, True, True, True)
        with self.assertRaises(ReflectionError):
            gather_progress_result('progress_visible', 0, True, False, False)

    def test_active_interactions_and_result_tracker_lifecycle(self):
        actions = [{'target': 'node:1', 'client_started': True, 'client_ended': False,
                    'object_index': 10, 'serial_number': 20}]
        self.assertEqual(len(active_interactions(actions)), 1)
        tracker = GatherResultTracker(1080001, 'node:1')
        hidden = GatherProgressFrame('s:1', 'progress_hidden')
        self.assertIsNone(tracker.observe(actions, hidden))
        visible = GatherProgressFrame('s:1', 'progress_visible', 1080001, False, False, False)
        self.assertIsNone(tracker.observe(actions, visible))
        self.assertTrue(tracker.started)
        with self.assertRaises(ReflectionError):
            tracker.observe(actions, hidden)
        tracker2 = GatherResultTracker(1080001, 'node:1')
        self.assertIsNone(tracker2.observe(actions, visible))
        done = GatherProgressFrame('s:1', 'progress_visible', 1080001, True, True, False)
        self.assertEqual(tracker2.observe(actions, done), 'success')
        with self.assertRaises(ReflectionError):
            tracker2.observe(actions, done)


class ActivityAdapterTests(unittest.TestCase):
    def test_slow_observation_does_not_appear_fresh_at_dispatch(self):
        from aion.activities import ActivityTarget, ActivityObservation
        from unittest.mock import Mock
        target=ActivityTarget('node','Node',1,130)
        observer=Mock(return_value=WorldFrame(ActivityObservation('s:1',1,1,gatherables=(target,))))
        policy=ActivityPolicy('gathering');policy.start()
        dispatcher=Mock()
        adapter=ActivityAdapter(policy,observer,dispatcher,clock=lambda:3)
        self.assertIsNone(adapter.tick(1))
        dispatcher.gather.assert_not_called()
        self.assertIsNone(policy.pending)

    def test_reverification_cannot_extend_delivery_deadline(self):
        from aion.activities import ActivityTarget, ActivityObservation
        from unittest.mock import Mock
        target=ActivityTarget('node','Node',1,130)
        times=iter((1,17))
        frames=iter((WorldFrame(ActivityObservation('s:1',1,1,gatherables=(target,))),
                     WorldFrame(ActivityObservation('s:1',17,2,gatherables=(target,)))))
        policy=ActivityPolicy('gathering');policy.start()
        dispatcher=Mock()
        adapter=ActivityAdapter(policy,lambda now:next(frames),dispatcher,clock=lambda:next(times))
        self.assertEqual(adapter.tick(1).operation,'gather')
        dispatcher.gather.assert_not_called()
        self.assertFalse(policy.running)
        self.assertIsNone(policy.pending)

    def test_external_combat_guard_cannot_suspend_action_deadline(self):
        from aion.activities import ActivityTarget, ActivityObservation
        from unittest.mock import Mock
        policy = ActivityPolicy('gathering')
        policy.start()
        obs = ActivityObservation('s:1', 1, 1, gatherables=(ActivityTarget('node','Node',300,130),))
        command=policy.step(obs,1)
        policy.acknowledge(command,True,1)
        observer=Mock()
        adapter=ActivityAdapter(policy,observer,Mock(),combat_active=lambda:True)
        self.assertIsNone(adapter.tick(17))
        self.assertFalse(policy.running)
        observer.assert_not_called()

    def test_future_inventory_evidence_does_not_confirm_receipt(self):
        from dataclasses import replace
        from aion.activities import ActivityObservation
        from aion.gather_receipt import GatherEvidence, GatherReceipt
        from unittest.mock import Mock
        baseline=GatherEvidence('s:1','node',1,((123,1),),True,None,False,False)
        policy=ActivityPolicy('gathering')
        adapter=ActivityAdapter(policy,Mock(),Mock())
        adapter.receipt=GatherReceipt(baseline)
        adapter.receipt.observe(replace(baseline,observed_at=2,interaction_owner='node',
            interaction_active=True,progress_visible=True))
        adapter.receipt_sent_at=1
        future=replace(baseline,observed_at=100,inventory=((123,2),))
        frame=WorldFrame(ActivityObservation('s:1',3,1),gather_evidence=(future,))
        adapter._observe_receipt(frame,3)
        self.assertEqual(adapter.completed_gathers,{})
        self.assertIsNotNone(adapter.receipt)

    def test_adapter_waits_for_owned_extraction_and_inventory_gain(self):
        from dataclasses import replace
        from aion.activities import ActivityTarget
        from aion.gather_receipt import GatherEvidence
        target = ActivityTarget('node', 'Node', 1, 130)
        before = GatherEvidence('s:1', 'node', 1, ((123, 1),), True, None, False, False)
        state = {'evidence': before}
        revisions = ActivityRevisionTracker()
        def observer(now):
            return WorldFrame(revisions.observe('s:1', now, gatherables=(target,)),
                              gather_evidence=(state['evidence'],))
        class Dispatcher:
            requires_gather_evidence = True
            calls = 0
            def gather(self, *args, **kwargs):
                self.calls += 1
                return True
        policy = ActivityPolicy('gathering')
        policy.start()
        dispatcher = Dispatcher()
        adapter = ActivityAdapter(policy, observer, dispatcher)
        self.assertEqual(adapter.tick(1).operation, 'gather')
        state['evidence'] = replace(before, observed_at=2, interaction_owner='node',
                                    interaction_active=True, progress_visible=True)
        self.assertIsNone(adapter.tick(2))
        self.assertEqual(dispatcher.calls, 1)
        state['evidence'] = replace(before, observed_at=3, inventory=((123, 2),))
        self.assertEqual(adapter.tick(3).operation, 'gather')
        self.assertEqual(dispatcher.calls, 2)
        self.assertEqual(adapter.completed_gathers, {'node': 1})

    def test_live_gather_without_receipt_baseline_is_not_dispatched(self):
        from aion.activities import ActivityTarget
        from aion.activity_adapter import LiveActivityDispatcher
        from unittest.mock import Mock
        target = ActivityTarget('node', 'Node', 1, 130)
        revisions = ActivityRevisionTracker()
        transport = Mock()
        policy = ActivityPolicy('gathering')
        policy.start()
        adapter = ActivityAdapter(policy, lambda now: WorldFrame(
            revisions.observe('s:1', now, gatherables=(target,))), LiveActivityDispatcher(transport))
        adapter.tick(1)
        transport.collect.assert_not_called()
        self.assertFalse(policy.running)

    def test_receipt_and_quest_progress_increment_revision(self):
        from aion.activities import Quest
        revisions = ActivityRevisionTracker()
        first = revisions.observe('s:1', 1, quests=(Quest('q', 'active', progress=(0,)),))
        second = revisions.observe('s:1', 2, quests=(Quest('q', 'active', progress=(1,)),))
        third = revisions.observe('s:1', 3, quests=(Quest('q', 'active', progress=(1,)),),
                                  completed_gathers=(('node', 1),))
        self.assertEqual([first.revision, second.revision, third.revision], [1, 2, 3])
        self.assertEqual(third.completed_gathers, (('node', 1),))

    def test_live_observer_uses_character_scope_and_gather_busy_state(self):
        from unittest.mock import Mock
        from aion.activity_adapter import LiveActivityObserver
        from aion.macro_loop import MacroSnapshot, SnapshotUnavailable
        reader = Mock(session='process:1')
        reader.snapshot.return_value = MacroSnapshot('character:1', 1, 100, 100, False, None,
                                                    player_identity=(10, 20))
        reader.gather_sources.return_value = {'player_present': True, 'session': 'process:1',
                                             'player_identity': [10, 20], 'character_session_identity':(30,40), 'targets': []}
        reader.gather_progress.return_value = GatherProgressFrame('process:1', 'progress_visible',1080001,False,False,False)
        identity={'player_present':True,'session':'process:1','player_identity':(10,20),
                  'character_session_identity':(30,40)}
        reader.inventory.return_value={**identity,'read_consistency_verified':True,'inventory_capacity_observed':True,
            'primary_bag_domain_classified':True,'primary_bag_domain':1,'observed_domains':[1,2,4,8,128],
            'capacity':10,'used_slots':0,'free_slots':10,'items':[]}
        reader.interactions.return_value={**identity,'receipt_eligible':True,'layout_code_validated':True,'actions':[]}
        observer = LiveActivityObserver(reader)
        obs = observer(1).observation
        self.assertEqual(obs.session, 'character:1')
        self.assertTrue(obs.busy)
        reader.gather_sources.return_value['player_identity'] = [11, 20]
        with self.assertRaises(SnapshotUnavailable):observer(2)

    def test_stop_during_reverification_prevents_dispatch(self):
        from aion.activities import ActivityTarget
        from unittest.mock import Mock
        target = ActivityTarget('node', 'Node', 1, 130)
        revisions = ActivityRevisionTracker()
        calls = []
        def observer(now):
            calls.append(now)
            return WorldFrame(revisions.observe('s:1', now, gatherables=(target,)))
        policy = ActivityPolicy('gathering')
        policy.start()
        dispatcher = Mock()
        adapter = ActivityAdapter(policy, observer, dispatcher, cancelled=lambda: len(calls) >= 2)
        self.assertEqual(adapter.tick(1).operation, 'gather')
        dispatcher.gather.assert_not_called()
        self.assertFalse(policy.running)
        self.assertIsNone(policy.pending)

    def test_gather_requires_confirmed_mastery(self):
        raw = {'identity': (10, 20), 'environment_key': '100',
               'interaction_range_engine_units': 130, 'distance_engine_units': 300,
               'source': {'id': 1080001, 'name': 'Od_01'}}
        for value in (None, False, True):
            with self.subTest(mastery=value):
                raw['mastery_requirement_met'] = value
                self.assertEqual(build_gather_targets([raw])[0].valid, value is True)
                self.assertTrue(build_gather_targets([raw], require_mastery=False)[0].valid)

    def test_vertical_destination_stops_without_dispatch(self):
        from aion.activities import ActivityTarget
        from unittest.mock import Mock
        target = ActivityTarget('node', 'Node', 300, 130)
        revisions = ActivityRevisionTracker()
        def observer(now):
            return WorldFrame(revisions.observe('s:1', now, gatherables=(target,)),
                              player_position=(0, 0, 0),
                              target_positions={'node': (0, 0, 300)})
        policy = ActivityPolicy('gathering')
        policy.start()
        dispatcher = Mock()
        adapter = ActivityAdapter(policy, observer, dispatcher)
        self.assertEqual(adapter.tick(1).operation, 'navigate')
        dispatcher.navigate.assert_not_called()
        self.assertFalse(policy.running)
        self.assertIsNone(policy.pending)

    def test_planar_direction_and_revision_tracker(self):
        dx, dy, dz = planar_direction((0.0, 0.0, 100.0), (30.0, 40.0, 250.0))
        self.assertAlmostEqual(dx, 0.6)
        self.assertAlmostEqual(dy, 0.8)
        self.assertEqual(dz, 0.0)
        with self.assertRaises(ValueError):
            planar_direction((0.0, 0.0, 0.0), (0.2, 0.2, 0.0), min_distance=1.0)
        revs = ActivityRevisionTracker()
        raw = [{'identity': (10, 20), 'environment_key': '100', 'profession': 'Od',
                'mastery_requirement_met': True, 'interaction_range_engine_units': 130,
                'distance_engine_units': 300.0, 'source': {'id': 1080001, 'name': 'Od_01'}}]
        targets = build_gather_targets(raw, professions=('Od',))
        obs1 = revs.observe('s:1', 1.0, position=(0.0, 0.0, 0.0), gatherables=targets)
        obs2 = revs.observe('s:1', 1.2, position=(0.0, 0.0, 0.0), gatherables=targets)
        self.assertEqual((obs1.revision, obs2.revision), (1, 1))
        obs3 = revs.observe('s:1', 1.5, position=(20.0, 0.0, 0.0), gatherables=targets)
        self.assertEqual(obs3.revision, 2)

    def test_diagonal_high_target_cannot_start_horizontal_only_pulses(self):
        from aion.activities import ActivityTarget
        from unittest.mock import Mock
        target=ActivityTarget('node','Node',500,130)
        revisions=ActivityRevisionTracker()
        def observer(now):
            return WorldFrame(revisions.observe('s:1',now,gatherables=(target,)),
                player_position=(0,0,0),target_positions={'node':(300,0,400)})
        policy=ActivityPolicy('gathering');policy.start();dispatcher=Mock()
        adapter=ActivityAdapter(policy,observer,dispatcher)
        adapter.tick(1)
        dispatcher.navigate.assert_not_called()
        self.assertFalse(policy.running)
        self.assertIn('vertical',policy.status)

    def test_unapproved_aerial_navigation_cannot_fall_back_to_ground_packet(self):
        from aion.activities import ActivityTarget
        from unittest.mock import Mock
        target=ActivityTarget('node','Node',500,130);revisions=ActivityRevisionTracker()
        def observer(now):
            return WorldFrame(revisions.observe('s:1',now,gatherables=(target,),flight_mode=5),
                player_position=(0,0,0),target_positions={'node':(500,0,0)},
                flight_state={'movement':{'MovementMode':5}})
        policy=ActivityPolicy('gathering');policy.start();dispatcher=Mock();dispatcher.supports_flight=False
        adapter=ActivityAdapter(policy,observer,dispatcher);adapter.tick(1)
        dispatcher.navigate.assert_not_called()
        self.assertFalse(policy.running)
        self.assertIn('aéreo',policy.status)

    def test_adapter_navigate_then_gather_with_reverification_and_combat_guard(self):
        revs = ActivityRevisionTracker()
        state = {'dist': 300.0, 'player_pos': (0.0, 0.0, 0.0), 'combat': False}
        target_id = 'env:100:10:20:1080001'
        def observer(now):
            raw = [{'identity': (10, 20), 'environment_key': '100', 'profession': 'Od',
                    'mastery_requirement_met': True, 'interaction_range_engine_units': 130,
                    'distance_engine_units': state['dist'], 'source': {'id': 1080001, 'name': 'Od_01'}}]
            targets = build_gather_targets(raw)
            obs = revs.observe('s:1', now, position=state['player_pos'], gatherables=targets)
            return WorldFrame(obs, player_position=state['player_pos'],
                              target_positions={target_id: (300.0, 0.0, 0.0)})
        class Dispatcher:
            def __init__(self):
                self.calls = []
            def navigate(self, tid, *, direction, session):
                self.calls.append(('navigate', tid, direction, session))
                return True
            def gather(self, tid, *, session):
                self.calls.append(('gather', tid, session))
                return True
        policy = ActivityPolicy('gathering')
        policy.start()
        dispatcher = Dispatcher()
        adapter = ActivityAdapter(policy, observer, dispatcher, combat_active=lambda: state['combat'])
        state['combat'] = True
        self.assertIsNone(adapter.tick(1.0))
        state['combat'] = False
        cmd1 = adapter.tick(1.1)
        self.assertEqual(cmd1.operation, 'navigate')
        state['dist'] = 100.0
        state['player_pos'] = (200.0, 0.0, 0.0)
        cmd2 = adapter.tick(1.5)
        self.assertEqual(cmd2.operation, 'gather')
        self.assertEqual([c[0] for c in dispatcher.calls], ['navigate', 'gather'])

    def test_adapter_navigation_arrived_at_target_completes_successfully(self):
        revs = ActivityRevisionTracker()
        target_id = 'env:100:10:20:1080001'
        state = {'dist': 200.0}
        def observer(now):
            raw = [{'identity': (10, 20), 'environment_key': '100', 'profession': 'Food',
                    'mastery_requirement_met': True, 'interaction_range_engine_units': 130,
                    'distance_engine_units': state['dist'], 'source': {'id': 1080001, 'name': 'Coriolus'}}]
            targets = build_gather_targets(raw)
            obs = revs.observe('s:1', now, position=(0.0, 0.0, 0.0), gatherables=targets)
            return WorldFrame(obs, player_position=(0.0, 0.0, 0.0),
                              target_positions={target_id: (state['dist'], 0.0, 0.0)})
        policy = ActivityPolicy('gathering')
        policy.start()
        class Dispatcher:
            requires_gather_evidence = False
            def navigate(self, *a, **k): return True
            def gather(self, *a, **k): return True
        adapter = ActivityAdapter(policy, observer, Dispatcher())
        # Step 1: 200 units away -> navigate
        cmd = adapter.tick(1.0)
        self.assertEqual(cmd.operation, 'navigate')
        # Step 2: Now at 80 units (within interaction range 130) -> completes navigate, starts gather
        state['dist'] = 80.0
        cmd2 = adapter.tick(1.1)
        self.assertTrue(policy.running)
        self.assertEqual(cmd2.operation, 'gather')
        self.assertNotIn('Ação não confirmada', policy.status)

    def test_adapter_destination_within_minimum_planar_distance_completes_successfully(self):
        from unittest.mock import Mock
        revs = ActivityRevisionTracker()
        target_id = 'env:100:10:20:1080001'
        def observer(now):
            raw = [{'identity': (10, 20), 'environment_key': '100', 'profession': 'Food',
                    'mastery_requirement_met': True, 'interaction_range_engine_units': 130,
                    'distance_engine_units': 150.0, 'source': {'id': 1080001, 'name': 'Coriolus'}}]
            targets = build_gather_targets(raw)
            obs = revs.observe('s:1', now, position=(100.0, 100.0, 0.0), gatherables=targets)
            # Player is at (100.0, 100.0, 0.0) and target is at (100.0001, 100.0001, 50.0) -> planar dist < 1.0, dz <= 130
            return WorldFrame(obs, player_position=(100.0, 100.0, 0.0),
                              target_positions={target_id: (100.0001, 100.0001, 50.0)})
        policy = ActivityPolicy('gathering')
        policy.start()
        dispatcher = Mock()
        adapter = ActivityAdapter(policy, observer, dispatcher)
        cmd = adapter.tick(1.0)
        self.assertEqual(cmd.operation, 'navigate')
        self.assertTrue(policy.running)
        self.assertNotIn('Ação não confirmada', policy.status)

    def test_allow_passive_target_permits_navigation_and_gathering(self):
        from unittest.mock import Mock
        from aion.activity_adapter import LiveActivityDispatcher
        from aion.macro_loop import MacroSnapshot, MacroTarget
        transport = Mock()
        enemy = MacroTarget((99, 100), health=1500, maximum=1500, eligible=True, label='Inimigo Nv. 15')
        snap = MacroSnapshot('s:1', 1.0, 20000, 20000, False, enemy, player_identity=(10, 20))
        transport.snapshot.return_value = snap
        disp_default = LiveActivityDispatcher(transport, allow_passive_target=False)
        self.assertFalse(disp_default._ready(snap, 's:1'))
        disp_allowed = LiveActivityDispatcher(transport, allow_passive_target=True)
        self.assertTrue(disp_allowed._ready(snap, 's:1'))

    def test_adapter_navigate_retries_without_immediate_failure(self):
        from unittest.mock import Mock
        revs = ActivityRevisionTracker()
        target_id = 'env:100:10:20:1080001'
        def observer(now):
            raw = [{'identity': (10, 20), 'environment_key': '100', 'profession': 'Food',
                    'mastery_requirement_met': True, 'interaction_range_engine_units': 130,
                    'distance_engine_units': 250.0, 'source': {'id': 1080001, 'name': 'Coriolus'}}]
            targets = build_gather_targets(raw)
            obs = revs.observe('s:1', now, position=(0.0, 0.0, 0.0), gatherables=targets)
            return WorldFrame(obs, player_position=(0.0, 0.0, 0.0),
                              target_positions={target_id: (250.0, 0.0, 0.0)})
        policy = ActivityPolicy('gathering')
        policy.start()
        dispatcher = Mock()
        dispatcher.navigate.return_value = False
        adapter = ActivityAdapter(policy, observer, dispatcher)
        cmd = adapter.tick(1.0)
        self.assertEqual(cmd.operation, 'navigate')
        self.assertTrue(policy.running)
        self.assertNotEqual(policy.status, 'Ação não confirmada; confira o jogo antes de reiniciar')


