import unittest
from unittest.mock import Mock, patch
from aion.route_nav import RouteNavigator

class RouteNavigationTests(unittest.TestCase):
    def test_continuous_entry_is_blocked_before_game_access(self):
        from aion.macro_transport import MacroTransport
        transport=MacroTransport.__new__(MacroTransport)
        transport.reader=Mock()
        with self.assertRaisesRegex(RuntimeError,'continuo desativado'):
            transport.flight_movement_stream(None,(0,0,1))
        transport.reader.process.assert_not_called()

    def nav(self):
        nav = RouteNavigator.__new__(RouteNavigator)
        nav.transport = Mock()
        nav.log = Mock()
        nav.mount = Mock(return_value=True)
        nav.trace = []
        nav.fly_vertical = Mock(return_value=True)
        nav.mouse_final = False
        return nav

    def test_arrival_cancels_positional_move_without_legacy_route(self):
        nav = self.nav()
        nav.position = Mock(side_effect=[(1000, 0, 0), (1000, 0, 0), (50, 0, 0)])
        with patch('aion.route_nav.time.sleep'):
            self.assertIs(nav.go((0, 0, 0)), True)
        commands = nav.transport.auto_move.call_args_list
        self.assertEqual(len(commands), 2)
        self.assertTrue(commands[0].kwargs['map_position'])
        self.assertTrue(commands[1].kwargs['map_stop'])

    def test_same_horizontal_position_below_mountain_is_not_arrival(self):
        nav = self.nav()
        nav.position = Mock(return_value=(0, 0, 0))
        with patch('aion.route_nav.time.sleep'):
            self.assertFalse(nav.go((0, 0, 1000), timeout=0))
        commands = nav.transport.auto_move.call_args_list
        self.assertTrue(commands[0].kwargs['map_position'])
        self.assertTrue(commands[-1].kwargs['map_stop'])

    def test_prompt_interrupt_cancels_before_returning(self):
        nav = self.nav()
        self.assertEqual(nav.go((1000, 0, 0), interrupt=lambda: 'F apareceu'), 'F apareceu')
        self.assertTrue(nav.transport.auto_move.call_args.kwargs['map_stop'])
        nav.mount.assert_not_called()

    def test_failed_stop_is_not_reported_as_success(self):
        nav = self.nav()
        nav.transport.auto_move.side_effect = RuntimeError('stop failed')
        with self.assertRaisesRegex(RuntimeError, 'stop failed'):
            nav.go((1000, 0, 0), interrupt=lambda: 'F apareceu')

    def flight_sample(self, mode, position):
        return {'session':'s','player_identity':[1,2],'movement':{'MovementMode':mode},
                'position':{'position':position}}

    def test_advances_and_climbs_together_without_map_request(self):
        nav=self.nav();nav.reader=Mock();nav.wait_flight_ready=Mock()
        nav.reader.flight_stamina_ratio.return_value=0.8
        nav.reader.flight_state.side_effect=[self.flight_sample(1,(0,0,0)),
            self.flight_sample(5,(0,0,0)),self.flight_sample(5,(0,0,900)),
            self.flight_sample(5,(1000,0,1000))]
        with patch('aion.route_nav.time.sleep'):
            self.assertIs(nav.go_flight((1000,0,1000)),True)
        nav.transport.flight_takeoff.assert_called_once()
        pulses=nav.transport.flight_movement_pulse.call_args_list
        direction=pulses[0].args[1]
        self.assertGreater(direction[0],0.0)
        self.assertGreater(direction[2],0.0)
        self.assertAlmostEqual(direction[0],direction[2])
        self.assertAlmostEqual(sum(v*v for v in direction),1.0)
        nav.transport.flight_movement_stream.assert_not_called()
        self.assertGreater(pulses[1].args[1][0],0.9)
        self.assertEqual(len(pulses),2)
        self.assertTrue(all(c.kwargs.get('map_stop') for c in nav.transport.auto_move.call_args_list))

    def test_insufficient_stamina_does_not_take_off_or_move(self):
        nav=self.nav();nav.reader=Mock()
        nav.reader.flight_state.return_value=self.flight_sample(1,(0,0,0))
        nav.reader.flight_stamina_ratio.return_value=0.6   # abaixo de 70%
        self.assertEqual(nav.go_flight((500,0,1000)),'aguardando estamina')
        nav.transport.flight_takeoff.assert_not_called()
        nav.transport.flight_movement_stream.assert_not_called()

    def test_unknown_stamina_blocks_aerial_route_before_approach(self):
        nav = self.nav()
        nav.flight = True
        nav.position = Mock(return_value=(0, 0, 0))
        nav.reader = Mock()
        nav.reader.flight_state.return_value = self.flight_sample(1, (0, 0, 0))
        nav.reader.flight_stamina_ratio.return_value = None

        self.assertEqual(nav.go((500, 0, 1000)), 'aguardando estamina')
        nav.transport.auto_move.assert_not_called()
        nav.transport.flight_takeoff.assert_not_called()

    def test_ground_approach_reaches_elevated_spot_without_takeoff(self):
        nav = self.nav()
        nav.flight = True
        nav.reader = Mock()
        nav.reader.flight_state.return_value = self.flight_sample(1, (0, 0, 0))
        nav.reader.flight_stamina_ratio.return_value = 0.80
        goal = (500, 0, 1000)
        nav.position = Mock(side_effect=[(0, 0, 0), (0, 0, 0), goal])
        nav.approach_below = Mock(return_value=True)

        self.assertIs(nav.go(goal), True)
        nav.approach_below.assert_called_once()
        nav.transport.flight_takeoff.assert_not_called()

    def test_downhill_spot_stays_on_ground_when_stuck(self):
        nav = self.nav()
        nav.flight = True
        nav.land = Mock(return_value=True)
        nav.position = Mock(return_value=(0, 0, 2000))
        nav.flight_telemetry = Mock()
        nav.go_flight = Mock()
        goal = (1000, 0, 0)

        with patch('aion.route_nav.time.sleep'), patch('aion.route_nav.time.monotonic', side_effect=[0, 0, 5, 5]):
            self.assertFalse(nav.go(goal, max_retries=0))

        self.assertTrue(nav.transport.auto_move.call_args_list[0].kwargs['map_position'])
        self.assertTrue(nav.transport.auto_move.call_args_list[1].kwargs['map_stop'])
        nav.go_flight.assert_not_called()

    def test_native_map_route_can_detour_while_character_is_moving(self):
        nav = self.nav()
        goal = (1000, 0, 0)
        nav.position = Mock(side_effect=[(0, 0, 0), (0, 0, 0),
                                         (0, 350, 0), (-200, 700, 0), goal])
        with patch('aion.route_nav.time.sleep'), patch('aion.route_nav.time.monotonic',
                                                       side_effect=[0, 0, 1, 1, 6, 6, 7, 7]):
            self.assertIs(nav.go(goal), True)
        commands = nav.transport.auto_move.call_args_list
        self.assertEqual(len(commands), 2)
        self.assertTrue(commands[0].kwargs['map_position'])
        self.assertTrue(commands[1].kwargs['map_stop'])

    def test_failed_takeoff_confirmation_does_not_send_movement(self):
        nav=self.nav();nav.reader=Mock()
        nav.reader.flight_state.return_value=self.flight_sample(1,(0,0,0))
        nav.reader.flight_stamina_ratio.return_value=0.9
        nav.wait_flight_ready=Mock(side_effect=RuntimeError('voo nao confirmado'))
        with self.assertRaisesRegex(RuntimeError,'voo nao confirmado'):
            nav.go_flight((500,0,1000))
        nav.transport.flight_movement_stream.assert_not_called()
        nav.transport.auto_move.assert_not_called()

    def test_already_flying_does_not_toggle_flight_again(self):
        nav=self.nav();nav.reader=Mock();nav.wait_flight_ready=Mock()
        nav.reader.flight_state.side_effect=[self.flight_sample(5,(0,0,1000)),
            self.flight_sample(5,(0,0,1000)),self.flight_sample(5,(1000,0,1000))]
        with patch('aion.route_nav.time.sleep'):
            self.assertIs(nav.go_flight((1000,0,1000)),True)
        nav.transport.flight_takeoff.assert_not_called()
        nav.transport.flight_movement_pulse.assert_called_once()
        nav.transport.flight_movement_stream.assert_not_called()

    def test_pulses_stop_after_f_prompt(self):
        nav=self.nav();nav.reader=Mock();nav.wait_flight_ready=Mock()
        nav.reader.flight_state.return_value=self.flight_sample(5,(0,0,1000))
        interrupt=Mock(side_effect=[None,'F apareceu'])
        with patch('aion.route_nav.time.sleep'):
            self.assertEqual(nav.go_flight((1000,0,1000),interrupt=interrupt),'F apareceu')
        nav.transport.flight_movement_pulse.assert_called_once()
        nav.transport.flight_movement_stream.assert_not_called()

    def test_read_failure_does_not_send_another_pulse(self):
        nav=self.nav();nav.reader=Mock();nav.wait_flight_ready=Mock()
        nav.reader.flight_state.side_effect=[self.flight_sample(5,(0,0,1000)),
            self.flight_sample(5,(0,0,1000)),RuntimeError('read failed')]
        with patch('aion.route_nav.time.sleep'),self.assertRaisesRegex(RuntimeError,'read failed'):
            nav.go_flight((1000,0,1000))
        nav.transport.flight_movement_pulse.assert_called_once()
        nav.transport.flight_movement_stream.assert_not_called()

    def test_final_approach_uses_precision_pulse_not_cruise(self):
        nav=self.nav();nav.reader=Mock();nav.wait_flight_ready=Mock()
        nav.reader.flight_state.side_effect=[self.flight_sample(5,(0,0,1000)),
            self.flight_sample(5,(0,0,1000)),self.flight_sample(5,(250,0,1000))]
        with patch('aion.route_nav.time.sleep'):
            self.assertIs(nav.go_flight((250,0,1000)),True)
        nav.transport.flight_movement_stream.assert_not_called()
        nav.transport.flight_movement_pulse.assert_called_once()
        self.assertLessEqual(nav.transport.flight_movement_pulse.call_args.kwargs['duration_ms'],80)

    def test_collection_settle_rejects_drift_out_of_range(self):
        nav=self.nav();nav.position=Mock(side_effect=[(100,0,0),(250,0,0)])
        with patch('aion.route_nav.time.sleep'):
            self.assertFalse(nav.settle_for_collection((0,0,0)))

    def test_collection_settle_requires_multiple_stationary_reads(self):
        nav=self.nav();nav.position=Mock(side_effect=[(100,0,0),(101,0,0),(101,0,0)])
        with patch('aion.route_nav.time.sleep'):
            self.assertTrue(nav.settle_for_collection((0,0,0)))
        self.assertEqual(nav.position.call_count,3)

    def test_large_reverse_position_jump_aborts_without_another_pulse(self):
        nav=self.nav();nav.reader=Mock();nav.wait_flight_ready=Mock()
        nav.reader.flight_state.side_effect=[self.flight_sample(5,(0,0,0)),
            self.flight_sample(5,(0,0,1000)),self.flight_sample(5,(0,0,-1000))]
        with patch('aion.route_nav.time.sleep'):
            self.assertEqual(nav.go_flight((0,0,2000)),'voo interrompido')
        nav.transport.flight_movement_pulse.assert_called_once()
        nav.transport.flight_takeoff.assert_not_called()

    def test_failed_dismount_defers_collection(self):
        nav = self.nav()
        nav.mounted = Mock(return_value=True)
        with patch('aion.route_nav.time.monotonic', side_effect=[0, 7]):
            self.assertFalse(nav.prepare_collect(timeout=6))

class FlightReadinessTests(unittest.TestCase):
    def sample(self, auto_state, identity=(1,2)):
        return {'session':'s','player_identity':list(identity),
                'movement':{'MovementMode':5},'auto_move_state':auto_state}

    def test_waits_until_takeoff_ends_and_resets_stability_counter(self):
        nav=RouteNavigator.__new__(RouteNavigator)
        nav.reader=Mock()
        nav.transport=Mock()
        nav.reader.flight_state.side_effect=[self.sample(v) for v in (1,0,1,0,0,0)]
        with patch('aion.route_nav.time.sleep'):
            nav.wait_flight_ready()
        self.assertEqual(nav.reader.flight_state.call_count,6)
        nav.transport.flight_takeoff.assert_not_called()
        nav.transport.auto_move.assert_not_called()

    def test_timeout_does_not_send_another_action(self):
        nav=RouteNavigator.__new__(RouteNavigator)
        nav.transport=Mock()
        with patch('aion.route_nav.time.monotonic',side_effect=[0,5]),self.assertRaisesRegex(RuntimeError,'nao estabilizou'):
            nav.wait_flight_ready(timeout=4)
        nav.transport.flight_takeoff.assert_not_called()
        nav.transport.auto_move.assert_not_called()

    def test_changed_identity_aborts_preparation(self):
        nav=RouteNavigator.__new__(RouteNavigator)
        nav.reader=Mock()
        nav.reader.flight_state.side_effect=[self.sample(1),self.sample(0,identity=(3,4))]
        with patch('aion.route_nav.time.sleep'),self.assertRaisesRegex(RuntimeError,'sessao mudou'):
            nav.wait_flight_ready()

if __name__ == '__main__':
    unittest.main()


class FlyVerticalTests(unittest.TestCase):
    def sample(self, mode, z):
        return {'session':'s','player_identity':[1,2],'movement':{'MovementMode':mode},'position':{'position':(0,0,z)}}

    def nav(self, zs, mode=5):
        nav = RouteNavigator.__new__(RouteNavigator)
        nav.transport = Mock(); nav.log = Mock(); nav.trace = []; nav.reader = Mock()
        nav.reader.flight_state.side_effect = [self.sample(mode, z) for z in zs]
        return nav

    def test_holds_fly_up_until_near_height_then_releases(self):
        nav = self.nav([0, 300, 900, 1850])
        with patch('aion.route_nav.time.sleep'):
            self.assertIs(nav.fly_vertical((0, 0, 2000)), True)
        calls = nav.transport.button_action.call_args_list
        self.assertEqual(calls[0].args[1], 'Move_FlyUp'); self.assertNotIn('release', calls[0].kwargs)
        self.assertEqual(calls[-1].args[1], 'Move_FlyUp'); self.assertTrue(calls[-1].kwargs['release'])

    def test_descends_with_fly_down(self):
        nav = self.nav([2000, 1000, 100])
        with patch('aion.route_nav.time.sleep'):
            self.assertIs(nav.fly_vertical((0, 0, 0)), True)
        self.assertEqual(nav.transport.button_action.call_args_list[0].args[1], 'Move_FlyDown')

    def test_close_height_sends_nothing(self):
        nav = self.nav([1950])
        self.assertIs(nav.fly_vertical((0, 0, 2000)), True)
        nav.transport.button_action.assert_not_called()

    def test_lost_flight_releases_button(self):
        nav = self.nav([0, 0])
        nav.reader.flight_state.side_effect = [self.sample(5, 0), self.sample(1, 0)]
        with patch('aion.route_nav.time.sleep'):
            self.assertEqual(nav.fly_vertical((0, 0, 2000)), 'voo interrompido')
        self.assertTrue(nav.transport.button_action.call_args_list[-1].kwargs['release'])


class ApproachBelowTests(unittest.TestCase):
    def nav(self, positions):
        nav = RouteNavigator.__new__(RouteNavigator)
        nav.transport = Mock(); nav.log = Mock(); nav.trace = []
        nav.mount = Mock(return_value=True); nav.send_goal = Mock(return_value=True); nav.stop = Mock()
        nav.position = Mock(side_effect=positions)
        return nav

    def test_walks_until_horizontally_below_then_stops(self):
        nav = self.nav([(2000, 0, 0), (1000, 0, 0), (100, 0, 50)])
        with patch('aion.route_nav.time.sleep'):
            self.assertIs(nav.approach_below((0, 0, 1500)), True)
        nav.send_goal.assert_called_once(); nav.stop.assert_called_once()

    def test_already_below_does_not_move(self):
        nav = self.nav([(100, 0, 0)])
        self.assertIs(nav.approach_below((0, 0, 1500)), True)
        nav.send_goal.assert_not_called()



class MouseFinalTests(unittest.TestCase):
    def sample(self, pos, mode=5):
        return {'session':'s','player_identity':[1,2],'movement':{'MovementMode':mode},'position':{'position':pos}}

    def nav(self, positions, mode=5):
        nav = RouteNavigator.__new__(RouteNavigator)
        nav.transport = Mock(); nav.log = Mock(); nav.trace = []; nav.reader = Mock()
        nav.position = Mock(return_value=positions[0])
        nav.reader.flight_state.side_effect = [self.sample(p, mode) for p in positions[1:]]
        cam = Mock(per_send=1.0, pitch_per_send=-0.67); nav._release = Mock(); cam.yaw.return_value = 0.0; cam.pitch.return_value = 0.0
        nav.camera = cam
        restore = Mock(); nav._cursor_guard = Mock(return_value=(Mock(), restore, True)); nav.restore = restore; nav._mouse_flag = Mock(return_value=1)
        return nav

    def test_far_uses_autorun_then_w_and_restores_cursor(self):
        # 3000 longe: corrida; depois 900: W; depois chegou
        nav = self.nav([(0,0,0), (0,0,0), (2100,0,0), (2100,0,0), (2950,0,0), (2950,0,0)])
        nav._w_burst = Mock()
        with patch('aion.route_nav.time.sleep'):
            self.assertIs(nav.fly_final_with_mouse((3000,0,0)), True)
        nav.camera.face.assert_called()
        self.assertEqual(nav.transport.autorun_toggle.call_count, 2)   # liga e desliga uma vez
        nav._w_burst.assert_called_once()
        nav.restore.assert_called_once()

    def test_lost_flight_turns_off_run_and_restores_cursor(self):
        nav = self.nav([(0,0,0), (100,0,0)], mode=1)
        with patch('aion.route_nav.time.sleep'):
            self.assertEqual(nav.fly_final_with_mouse((1000,0,0)), 'voo interrompido')
        nav.transport.autorun_toggle.assert_not_called()
        nav.restore.assert_called_once()

    def test_already_there_does_not_touch_cursor(self):
        nav = self.nav([(1000,0,50)])
        self.assertIs(nav.fly_final_with_mouse((1000,0,0)), True)
        nav._cursor_guard.assert_not_called()


class TransientFlightTests(unittest.TestCase):
    def sample(self, z):
        return {'session':'s','player_identity':[1,2],'movement':{'MovementMode':5},'position':{'position':(0,0,z)}}

    def test_transient_read_during_climb_does_not_abort_and_button_is_released(self):
        from aion.native_player import RegistryChanged
        nav = RouteNavigator.__new__(RouteNavigator)
        nav.transport = Mock(); nav.log = Mock(); nav.trace = []; nav.reader = Mock()
        nav.reader.flight_state.side_effect = [self.sample(0), RegistryChanged('x'), self.sample(900), self.sample(1900)]
        with patch('aion.route_nav.time.sleep'):
            self.assertIs(nav.fly_vertical((0, 0, 2000)), True)
        self.assertTrue(nav.transport.button_action.call_args_list[-1].kwargs['release'])

    def test_release_retries_until_it_works(self):
        nav = RouteNavigator.__new__(RouteNavigator)
        nav.transport = Mock(); nav.log = Mock()
        nav.transport.button_action.side_effect = [RuntimeError('falhou'), None]
        with patch('aion.route_nav.time.sleep'):
            self.assertTrue(nav._release('Move_FlyUp'))
        self.assertEqual(nav.transport.button_action.call_count, 2)
