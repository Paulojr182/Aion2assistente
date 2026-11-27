import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock,patch
from aion.gather_routine import GatherRoutine
from aion.gather_nodes import GatherNodes

class GatherPrecisionTests(unittest.TestCase):
    def routine(self):
        nav=SimpleNamespace(flight=True,settle_for_collection=Mock(return_value=True),position=Mock(return_value=(100,0,0)))
        transport=Mock();transport.snapshot.return_value=SimpleNamespace(player_health=100,target=None)
        routine=GatherRoutine(nav,transport,Mock(),log=Mock())
        routine.prompt=Mock(return_value=True)
        return routine

    def test_prompt_must_refer_to_the_selected_node(self):
        routine = self.routine()
        del routine.prompt
        routine.expected_gather_key = (1, 100, 0)
        reading = {'prompt_verified': True, 'dispatch_eligible': True,
                   'resolved_action': 197, 'selection_enabled': True,
                   'selected_key': (1, 200, 0)}
        routine.reader.contextual.return_value = reading
        self.assertFalse(routine.prompt())
        reading['selected_key'] = (1, 100, 0)
        self.assertTrue(routine.prompt())

    def test_f_is_not_sent_when_arrival_has_not_stabilized(self):
        routine=self.routine();routine.nav.settle_for_collection.return_value=False;routine.prompt.return_value=False
        self.assertEqual(routine.collect_here(goal=(0,0,0)),0)
        routine.transport.collect.assert_not_called()
        self.assertTrue(routine.needs_reapproach)

    def test_f_is_not_sent_after_drifting_out_of_range(self):
        routine=self.routine();routine.nav.position.return_value=(520,0,0)   # alem de 450
        self.assertEqual(routine.collect_here(goal=(0,0,0)),0)
        routine.transport.collect.assert_not_called()
        self.assertTrue(routine.needs_reapproach)

    def test_unconfirmed_attempt_is_not_repeated_in_place(self):
        routine=self.routine();routine.wait_collection=Mock(return_value=False)
        self.assertEqual(routine.collect_here(goal=(0,0,0)),1)
        routine.transport.collect.assert_called_once()
        self.assertTrue(routine.needs_reapproach)

    def test_large_position_reset_stops_without_f_or_reapproach(self):
        routine=self.routine();routine.nav.position.return_value=(1200,0,0)
        self.assertEqual(routine.collect_here(goal=(0,0,0)),0)
        self.assertTrue(routine.position_reset)
        routine.transport.collect.assert_not_called()

    def test_hud_progress_must_start_and_finish(self):
        routine=self.routine();routine.progress_stage=Mock(side_effect=['progress_visible','progress_hidden','progress_hidden'])
        with patch('aion.gather_routine.time.sleep'),patch('aion.gather_routine.time.monotonic',side_effect=[0,0.1,0.2,0.3]):
            self.assertTrue(routine.wait_collection())

    def test_failed_hud_attempts_never_complete_the_spot(self):
        routine=self.routine()
        routine.nav.go=Mock(return_value='F apareceu')
        routine.next_spot=Mock(return_value=(10,'spot',{'source':{'name':'Od'},'position':{'position':(0,0,0)}}))
        routine.wait_collection=Mock(return_value=False)
        routine.stop=lambda:'spot' in routine.retry_at
        with patch('aion.gather_routine.time.sleep'):
            stats=routine.run(max_spots=1)
        self.assertEqual(stats['spots'],0)
        self.assertEqual(routine.transport.collect.call_count,3)
        self.assertNotIn('spot',routine.done)

    def test_hud_confirmed_collection_completes_one_spot(self):
        routine=self.routine()
        routine.nav.go=Mock(return_value='F apareceu')
        routine.next_spot=Mock(return_value=(10,'spot',{'source':{'name':'Od'},'position':{'position':(0,0,0)}}))
        routine.wait_collection=Mock(return_value=True)
        routine.prompt.side_effect=[True,False,False]
        with patch('aion.gather_routine.time.sleep'):
            stats=routine.run(max_spots=1)
        self.assertEqual(stats['spots'],1)
        routine.transport.collect.assert_called_once()
        self.assertIn('spot',routine.done)

    def test_radius_keeps_only_spots_near_start_and_picks_nearest(self):
        routine=self.routine();routine.anchor=(0,0,0);routine.radius=1000
        def row(n,x,z=0):return {'source':{'name':n},'mastery_requirement_met':True,'position':{'position_observed':True,'position':(x,0,z)}}
        routine.reader.gather_sources.return_value={'targets':[row('longe',5000),row('alto',600,1500),row('chao',900)]}
        with patch('aion.gather_routine.format_gather_identity',side_effect=lambda r:r['source']['name']):
            pick=routine.next_spot()
        self.assertEqual(pick[1],'chao')   # 'longe' fora do raio; 'chao' mais perto em 3D que 'alto'

    def test_one_missing_scan_does_not_start_waypoint(self):
        routine = self.routine()
        routine.waypoints = [(5000, 0, 0)]
        routine.goto_next_waypoint = Mock()
        spot = (10, 'diamond', {'source': {'name': 'Diamante'}, 'position': {'position': (0, 0, 0)}})
        routine.next_spot = Mock(side_effect=[None, spot])
        routine.nav.go = Mock(return_value='F apareceu')
        routine.collect_here = Mock(return_value=1)

        with patch('aion.gather_routine.time.sleep'):
            self.assertEqual(routine.run(max_spots=1)['spots'], 1)

        routine.goto_next_waypoint.assert_not_called()

    def test_saved_waypoint_updates_center_only_after_precise_arrival(self):
        routine = self.routine()
        routine.waypoint_map = '/Game/Verteron'
        routine.anchor = (100, 0, 0)
        routine.waypoints = [(5000, 0, 0), (6000, 0, 0)]
        routine.nav.go = Mock(side_effect=[False, True])
        with patch('aion.gather_routine.time.sleep'):
            self.assertTrue(routine.goto_next_waypoint())
            self.assertEqual(routine.anchor, (100, 0, 0))
            self.assertTrue(routine.goto_next_waypoint())
        self.assertEqual(routine.anchor, (6000, 0, 0))
        self.assertEqual(routine.nav.go.call_args.kwargs['reach'], 180.0)
        self.assertEqual(routine.nav.go.call_args.kwargs['max_retries'], 1)

    def test_waypoint_stops_for_new_resource_without_moving_search_center(self):
        routine = self.routine()
        routine.anchor = (0, 0, 0)
        routine.waypoints = [(5000, 0, 0)]
        routine.next_spot = Mock(return_value=(10, 'diamond', {}))
        routine.nav.go = Mock(side_effect=lambda *args, interrupt, **kwargs: interrupt())

        self.assertTrue(routine.goto_next_waypoint())
        self.assertEqual(routine.anchor, (0, 0, 0))
        routine.next_spot.assert_called_once()

    def test_saved_route_keeps_destination_when_its_resource_appears(self):
        routine = self.routine()
        routine.waypoint_map = routine.map_scope = '/Game/Verteron'
        routine.waypoints = [(5000, 0, 0), (6000, 0, 0)]
        spot = (100, 'diamond', {'source': {'name': 'Diamante'}, 'position': {'position': (5000, 0, 0)}})
        routine.next_spot = Mock(return_value=spot)
        routine.nav.go = Mock(side_effect=lambda *args, interrupt, **kwargs: interrupt())
        self.assertTrue(routine.goto_next_waypoint())
        self.assertEqual(routine._wp_index, 0)
        routine.next_spot.assert_called_once_with(waypoint=(5000, 0, 0))

        routine.nav.go = Mock(return_value='F apareceu')
        routine.collect_here = Mock(return_value=1)
        self.assertEqual(routine.run(max_spots=1)['spots'], 1)
        self.assertEqual(routine.next_spot.call_args.kwargs, {'waypoint': (5000, 0, 0)})

    def test_failed_flight_skips_spot_and_keeps_farming(self):
        routine=self.routine()
        routine.nav.go=Mock(return_value='voo sem progresso')
        routine.next_spot=Mock(return_value=(10,'spot',{'source':{'name':'Od'},'position':{'position':(0,0,0)}}))
        routine.stop=lambda:'spot' in routine.retry_at
        with patch('aion.gather_routine.time.sleep'):
            routine.run()
        self.assertNotIn('spot',routine.done)

    def test_refused_f_returns_for_a_new_approach(self):
        routine = self.routine()
        routine.transport.collect.side_effect = OSError('recusado')
        self.assertEqual(routine.collect_here(goal=(0, 0, 0)), 0)
        self.assertTrue(routine.needs_reapproach)
        routine.transport.collect.assert_called_once()

    def test_no_spot_but_f_visible_collects_here(self):
        routine=self.routine();routine.next_spot=Mock(return_value=None)
        routine.collect_here=Mock(return_value=1)
        routine.stop=Mock(side_effect=[False,False,True,True])
        with patch('aion.gather_routine.time.sleep'):routine.run()
        routine.collect_here.assert_called()

    def test_no_spot_and_no_f_lands_once(self):
        routine=self.routine();routine.next_spot=Mock(return_value=None);routine.prompt.return_value=False
        routine.nav.land=Mock();routine.attacked=Mock(return_value=False)
        routine.stop=Mock(side_effect=[False,False,False,True,True])
        with patch('aion.gather_routine.time.sleep'):routine.run()
        routine.nav.land.assert_called_once()

    def test_confirmed_ground_approach_is_reused_for_the_same_node(self):
        routine = self.routine()
        row = {'source': {'id': 7, 'name': 'Diamante'},
               'position': {'position': (0, 0, 0), 'world': {'index': 8, 'serial': 9}}}
        routine.next_spot = Mock(return_value=(100, 'diamond', row))
        routine.nav.go = Mock(return_value='F apareceu')
        routine.nav._flight_state = Mock(return_value={
            'movement': {'MovementMode': 1}, 'position': {'position': (100, 0, 0)},
        })
        routine.collect_here = Mock(return_value=1)

        self.assertEqual(routine.run(max_spots=1)['spots'], 1)
        self.assertEqual(routine.ground_approaches[routine.node_key(row)], (100, 0, 0))

        routine.run(max_spots=2)
        self.assertEqual(routine.nav.go.call_args.args, ((100, 0, 0),))
        self.assertFalse(routine.nav.go.call_args.kwargs['allow_flight'])
        routine.collect_here.assert_called_with(goal=(0, 0, 0))

    def test_catalog_marker_matches_a_live_node_after_y_conversion(self):
        routine = self.routine()
        def node(definition, point):
            return {'definition_id': definition, 'source': {'name': str(definition)},
                    'mastery_requirement_met': True,
                    'position': {'position_observed': True, 'position': point}}
        catalog_node = node(1500021, (11321.494, -68691.648, 5134.107))
        routine.nav.position.return_value = (11310, -68680, 5134)
        routine.reader.gather_sources.return_value = {
            'targets': [node(8, routine.nav.position.return_value), catalog_node],
        }
        with TemporaryDirectory() as directory:
            store = GatherNodes(Path(directory) / 'nodes.sqlite3')
            self.assertEqual(store.import_markers([{'id': 'gatherable-1500021-1010-spot',
                'mapType': 'gatherable', 'coordinates': [[11321.494, 68691.648]]}]), 1)
            routine.catalog_markers = store.markers()
            with patch('aion.gather_routine.format_gather_identity', side_effect=lambda r: r['source']['name']):
                self.assertIs(routine.next_spot()[2], catalog_node)

    def test_confirmed_location_has_priority_only_on_its_saved_map(self):
        routine = self.routine()
        routine.nav.position.return_value = (0, 0, 0)
        world = {'index': 8, 'serial': 9}
        def node(name, source, x):
            return {'source': {'id': source, 'name': name}, 'mastery_requirement_met': True,
                    'position': {'position_observed': True, 'position': (x, 0, 0), 'world': world}}

        nearby = node('Coriolus', 8, 100)
        confirmed = node('Diamante', 7, 1000)
        report = {'map_scope': '/Game/Verteron', 'targets': [nearby, confirmed]}
        routine.reader.gather_sources.return_value = report
        with TemporaryDirectory() as directory:
            routine.node_store = GatherNodes(Path(directory) / 'nodes.sqlite3')
            routine.node_store.save(('/Game/Verteron', 7, 1000, 0, 0), (1100, 0, 0))
            with patch('aion.gather_routine.format_gather_identity', side_effect=lambda r: r['source']['name']):
                self.assertIs(routine.next_spot()[2], confirmed)
                routine.waypoint_map = '/Game/Verteron'
                routine.waypoints = [(1100, 0, 0)]
                self.assertIs(routine.next_spot()[2], confirmed)
                self.assertIsNone(routine.next_spot(waypoint=(1200, 0, 0)))
                report['targets'] = [nearby]
                self.assertIsNone(routine.next_spot())
                report['map_scope'] = '/Game/OtherMap'
                self.assertIsNone(routine.next_spot())
                routine.waypoint_map = None
                self.assertIs(routine.next_spot()[2], nearby)

    def test_exported_nodes_merge_without_overwriting_local_verification(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original = GatherNodes(root / 'original.sqlite3')
            imported = GatherNodes(root / 'imported.sqlite3')
            route = root / 'route.json'
            first = ('/Game/Verteron', 7, 0, 0, 0)
            second = ('/Game/Verteron', 7, 1000, 0, 0)
            original.save(first, (100, 0, 0))
            original.save(second, (1100, 0, 0))
            imported.save(first, (200, 0, 0))
            original.import_markers([{'id': 'gatherable-7-spot', 'mapType': 'gatherable',
                                      'coordinates': [[1200, 300]]}])
            self.assertEqual(original.export_file(route), 3)
            self.assertEqual(imported.import_file(route), 2)
            self.assertEqual(imported.markers(), {(7, 1200.0, -300.0)})
            self.assertEqual(imported.import_file(route), 0)
            self.assertEqual(imported.load(first), (200, 0, 0))
            self.assertEqual(imported.load(second), (1100, 0, 0))
            self.assertEqual(imported.confirmed_routes(), {
                '/Game/Verteron': [(200, 0, 0), (1100, 0, 0)],
            })

    def test_saved_approach_is_loaded_on_a_new_session_for_the_same_map(self):
        row = {'source': {'id': 7, 'name': 'Diamante'},
               'position': {'position': (0, 0, 0), 'world': {'index': 80, 'serial': 90}}}
        approach = (100, 0, 0)
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'nodes.sqlite3'
            key = ('/Game/Verteron', 7, 0, 0, 0)
            GatherNodes(path).save(key, approach)
            routine = self.routine()
            routine.node_store = GatherNodes(path)
            routine.map_scope = '/Game/Verteron'
            routine.next_spot = Mock(return_value=(100, 'new-actor', row))
            routine.nav.go = Mock(return_value='F apareceu')
            routine.collect_here = Mock(return_value=1)

            routine.run(max_spots=1)
            self.assertEqual(routine.nav.go.call_args.args, (approach,))
            self.assertIsNone(routine.node_store.load(('/Game/Altgard', *key[1:])))

    def test_rest_follows_the_node_when_its_actor_is_recreated(self):
        routine = self.routine()
        row = {
            'identity': (2, 3), 'environment_key': 99,
            'source': {'id': 7, 'name': 'Diamante'}, 'mastery_requirement_met': True,
            'position': {'position_observed': True, 'position': (0, 0, 0),
                         'world': {'index': 8, 'serial': 9}},
        }
        routine.reader.gather_sources.return_value = {'targets': [row]}
        routine.gathered_nodes[routine.node_key(row)] = 100.0
        with patch('aion.gather_routine.time.monotonic', return_value=399.0):
            self.assertIsNone(routine.next_spot())
        with patch('aion.gather_routine.time.monotonic', return_value=400.0):
            self.assertEqual(routine.next_spot()[1], 'env:99:2:3:7')

    def test_low_stamina_prefers_ground_spot(self):
        routine=self.routine();routine.anchor=None;routine.can_fly=Mock(return_value=False)
        def row(n,x,z):return {'source':{'name':n},'mastery_requirement_met':True,'position':{'position_observed':True,'position':(x,0,z)}}
        routine.reader.gather_sources.return_value={'targets':[row('alto',200,1500),row('chao',3000,0)]}
        with patch('aion.gather_routine.format_gather_identity',side_effect=lambda r:r['source']['name']):
            self.assertEqual(routine.next_spot()[1],'chao')
            routine.can_fly.return_value=True
            self.assertEqual(routine.next_spot()[1],'alto')

    def test_imported_aerial_od_at_player_height_still_requires_stamina(self):
        from aion.visual_map_navigation import VisualMapNavigation

        routine = self.routine()
        routine.nav.visual_map = VisualMapNavigation(
            None, None, (), None, None, None, None, aerial_odyle=[(200, 0)],
        )
        routine.reader.flight_stamina_ratio.return_value = 0.69
        def row(name, x):
            return {'source': {'name': name}, 'mastery_requirement_met': True,
                    'position': {'position_observed': True, 'position': (x, 0, 0)}}
        routine.reader.gather_sources.return_value = {'targets': [row('Od', 200), row('Coriolus', 3000)]}
        with patch('aion.gather_routine.format_gather_identity', side_effect=lambda item: item['source']['name']):
            self.assertEqual(routine.next_spot()[1], 'Coriolus')
            routine.reader.flight_stamina_ratio.return_value = 0.70
            self.assertEqual(routine.next_spot()[1], 'Od')
            routine.ground_only = True
            self.assertEqual(routine.next_spot()[1], 'Coriolus')

    def test_low_stamina_only_aerial_means_no_spot(self):
        routine=self.routine();routine.can_fly=Mock(return_value=False)
        routine.reader.gather_sources.return_value={'targets':[{'source':{'name':'alto'},'mastery_requirement_met':True,'position':{'position_observed':True,'position':(200,0,1500)}}]}
        with patch('aion.gather_routine.format_gather_identity',side_effect=lambda r:r['source']['name']):
            self.assertIsNone(routine.next_spot())

if __name__=='__main__':unittest.main()
