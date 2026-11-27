import os,unittest
import tkinter as tk
from unittest.mock import patch
import queue
from app_macro import App


@unittest.skipUnless(os.name=='nt','Own hidden Windows Tk panel')
class MacroPanelTests(unittest.TestCase):
    def setUp(self):
        # UI state tests must not register the user's saved global hotkey.
        # Multiple panels otherwise contend for it and open a modal warning.
        self.hotkey_patch=patch('app_macro.AttackHotkey')
        self.hotkey_mock=self.hotkey_patch.start()
        self.hotkey_mock.return_value.commands=queue.Queue()
        self.addCleanup(self.hotkey_patch.stop)
        self.root=tk.Tk();self.root.withdraw();self.app=App(self.root)
    def tearDown(self):
        self.app.closing=True
        self.app.hotkey.close()
        for identifier in self.root.tk.call('after','info'):self.root.after_cancel(identifier)
        self.root.destroy()
    def test_stopped_status_reenables_start_after_poll_finishes(self):
        self.app.busy=True
        self.app.events.put(('status',{'connected':True,'running':False,'state':'stopped','message':'Parado','macro_active':False}))
        self.app.events.put(('job_done',None));self.app.drain()
        self.assertEqual(str(self.app.start_button.cget('state')),'normal')
        self.assertEqual(self.app.macro.get(),'Desligado')

    def test_activity_failure_releases_requested_start_in_panel(self):
        self.app.want_running=True;self.app.busy=True
        self.app.events.put(('status',{'connected':True,'running':False,'state':'stopped',
            'requested_running':False,'message':'Extração não confirmada','macro_active':False}))
        self.app.events.put(('job_done',None));self.app.drain()
        self.assertFalse(self.app.want_running)
        self.assertEqual(str(self.app.start_button.cget('state')),'normal')

    def test_connection_keeps_queued_start_until_worker_receives_it(self):
        self.app.want_running=True;self.app.busy=True
        self.app.events.put(('connected',('test-pipe',{'connected':True,'running':False,
            'state':'stopped','requested_running':False,'message':'Pronto'})))
        self.app.events.put(('job_done',None));self.app.drain()
        self.assertTrue(self.app.want_running)
        self.assertTrue(self.app.pending_start)
    def test_error_does_not_restore_old_connected_badge(self):
        self.app.last_status={'connected':True,'running':True,'state':'attacking'}
        self.app.events.put(('error','Conexão encerrada'))
        self.app.events.put(('job_done',None));self.app.drain()
        self.assertEqual(self.app.badge.cget('text'),'Desconectado')
        self.assertFalse(self.app.want_running)
    def test_cancel_connection_does_not_queue_attack(self):
        self.app.want_running=True;self.app.stop()
        self.assertFalse(self.app.want_running)
        self.assertFalse(self.app.pending_start)
        self.assertTrue(self.app.cancel_connect.is_set())
    def test_running_panel_can_stop_and_unknown_macro_is_not_shown_off(self):
        self.app.apply_status({'connected':True,'running':True,'state':'waiting','message':'Aguardando','macro_active':None})
        self.assertEqual(str(self.app.stop_button.cget('state')),'normal')
        self.assertEqual(str(self.app.start_button.cget('state')),'disabled')
        self.assertEqual(self.app.macro.get(),'—')

    def test_panel_only_opens_combat_and_quests_as_routines(self):
        for removed_page in ('gathering', 'visual_gathering'):
            self.app.show(removed_page)
            self.assertEqual(self.app.current_page, 'combat')
            self.assertEqual(self.app.desired_task, 'start')
        self.app.show('quests')
        self.assertEqual(self.app.desired_task,'start_quests')
        self.assertEqual(self.app.start_button.cget('text'),'Iniciar missões')
        self.app.show('combat')
        self.assertEqual(self.app.desired_task,'start')

    def test_pending_quest_start_survives_a_page_change(self):
        self.app.show('quests')
        self.app.quest_vars = {1: tk.BooleanVar(value=True)}
        self.app.pipe = 'test-pipe'
        with patch.object(self.app, 'save_quest_selection'):
            self.app.start()
        self.app.show('combat')
        self.assertEqual(self.app.desired_task, 'start')
        with patch.object(self.app, 'check_relog'), patch.object(self.app, 'job') as job, \
             patch('app_macro.request', return_value={}) as request:
            self.app.poll()
            job.call_args.args[0]()
        request.assert_called_once_with('test-pipe', 'start_quests')

    def test_background_status_and_active_routine_are_independent_of_selected_page(self):
        self.app.show('combat')
        self.app.apply_status({'connected': True, 'running': True, 'state': 'waiting',
                               'window_foreground': False, 'routine': 'quests',
                               'player_health': 20, 'player_maximum': 25})
        self.assertEqual(self.app.game_focus.get(), 'Em segundo plano')
        self.assertEqual(self.app.relog_task, 'start_quests')

    def test_sync_explains_macro_incompatibility_instead_of_requesting_report(self):
        result = {'ok': False, 'missing_essential': [
            ['internal_action_fingerprints.h', 'macro_start_state', []],
            ['macro_state_templates.json', 'macro_start_state', []],
        ], 'message': 'Envie data/sync_result.json para atualizar o bot.'}
        with patch('app_macro.messagebox.showwarning') as warning:
            self.app.sync_done(result)
        message = warning.call_args.args[1]
        self.assertIn('Ataque automático', message)
        self.assertIn('Missões', message)
        self.assertNotIn('sync_result.json', message)
        self.assertEqual(self.app.status.get(), message)
