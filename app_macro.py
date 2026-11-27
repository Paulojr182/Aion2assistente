"""Desktop panel for automatic combat and tracked quests."""
import json,queue,subprocess,threading,time,uuid
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from aion.taskbar_status import set_overlay
from aion.attack_hotkey import AttackHotkey, parse_hotkey, capture_key
from aion.combat_protocol import request
from aion.friendly_names import monster_display_label

BASE=Path(__file__).resolve().parent


def bot_env():
    import os,sys
    python=Path(sys.executable)
    if python.name.lower()=='pythonw.exe':python=python.with_name('python.exe')
    return {**os.environ,'AION_BOT_PYTHON':str(python)}
BG='#0b1119';PANEL='#121e2b';TEXT='#e4edf7';MUTED='#a7bdd3';GOLD='#e8be71'


class App:
    def __init__(self,root):
        self.root=root;self.events=queue.Queue();self.pipe=None
        self.busy=False;self.want_running=False;self.pending_stop=False;self.pending_start=False;self.closing=False
        self.current_page='combat';self.desired_task='start';self.requested_task='start'
        self.pending_scan_page = None
        self.active_target_scan = None
        self.quest_rows = {}
        self.quest_scan_pending = False
        self.cancel_connect=threading.Event();self.last_status={}
        self.active_icon=False
        root.title('AION 2 | Ataque automático');root.geometry('1060x720');root.minsize(900,600);root.configure(bg=BG)
        root.protocol('WM_DELETE_WINDOW',self.close)
        style=ttk.Style(root);style.theme_use('clam')
        style.configure('.',background=PANEL,foreground=TEXT,fieldbackground='#1b2c3f',font=('Segoe UI',10))
        style.configure('TButton',padding=(16,10),borderwidth=0)
        style.map('TButton',background=[('active','#283c51')],foreground=[('disabled','#697b8e')])
        style.configure('Accent.TButton',background=GOLD,foreground=BG,font=('Segoe UI',10,'bold'))
        style.map('TCombobox',fieldbackground=[('readonly','#1b2c3f')],foreground=[('readonly',TEXT)],selectbackground=[('readonly','#1b2c3f')],selectforeground=[('readonly',TEXT)])
        rail=tk.Frame(root,bg='#101923',width=205);rail.pack(side='left',fill='y');rail.pack_propagate(False)
        tk.Label(rail,text='AION 2',bg='#101923',fg=GOLD,font=('Segoe UI',26,'bold')).pack(anchor='w',padx=22,pady=(28,2))
        tk.Label(rail,text='Assistente de combate',bg='#101923',fg=MUTED,font=('Segoe UI',9)).pack(anchor='w',padx=22,pady=(0,30))
        ttk.Button(rail,text='Ataque automático',command=lambda:self.show('combat')).pack(fill='x',padx=12,pady=3)
        ttk.Button(rail,text='Missões',command=lambda:self.show('quests')).pack(fill='x',padx=12,pady=3)
        ttk.Button(rail,text='Coleta',command=lambda:self.show('gather')).pack(fill='x',padx=12,pady=3)
        ttk.Button(rail,text='Como funciona',command=lambda:self.show('help')).pack(fill='x',padx=12,pady=3)
        self.sync_button=ttk.Button(rail,text='Sincronizar versão do jogo',command=self.sync_version)
        self.sync_button.pack(fill='x',padx=12,pady=(18,3))
        tk.Label(rail,text='Use depois que o AION 2\natualizar (jogo aberto).',justify='left',bg='#101923',fg=MUTED,font=('Segoe UI',8)).pack(anchor='w',padx=22)
        body=tk.Frame(root,bg=BG);body.pack(fill='both',expand=True,padx=27,pady=23)
        self.badge=tk.Label(body,text='Pronto para conectar',bg='#302b22',fg=GOLD,padx=12,pady=8,font=('Segoe UI',10,'bold'))
        self.badge.pack(anchor='w',pady=(0,22))
        self.heading=tk.Label(body,text='Ataque automático',bg=BG,fg=TEXT,font=('Segoe UI',25,'bold'));self.heading.pack(anchor='w')
        self.subtitle=tk.Label(body,text='O assistente executa o combo e procura outro inimigo após a derrota. O painel informa se o jogo está em segundo plano.',
            bg=BG,fg=MUTED,justify='left',wraplength=690,font=('Segoe UI',10));self.subtitle.pack(anchor='w',pady=(9,22))
        footer=tk.Frame(body,bg=BG);footer.pack(side='bottom',fill='x',pady=(12,0))
        self.content=tk.Frame(body,bg=BG);self.content.pack(fill='both',expand=True)
        self.status=tk.StringVar(value='Abra o AION 2 e entre no personagem para iniciar.')
        self.game_focus=tk.StringVar(value='—')
        self.health=tk.StringVar(value='—');self.target=tk.StringVar(value='Nenhum alvo confirmado')
        self.macro=tk.StringVar(value='—');self.detail=tk.StringVar(value='')
        self.hotkey_path=BASE/'data'/'attack_hotkey.json'
        self.hotkey_value=''
        self.hotkey_dialog=None
        self.hotkey=AttackHotkey(self.events)
        self.hotkey_button=ttk.Button(footer,text='Escolher tecla',command=self.configure_hotkey)
        self.hotkey_button.pack(side='left')
        try:
            saved=json.loads(self.hotkey_path.read_text(encoding='utf-8'))
            if isinstance(saved,str) and saved:
                self.hotkey.commands.put(parse_hotkey(saved))
        except (OSError,ValueError):
            pass
        self.connect_button=ttk.Button(footer,text='Conectar',command=self.connect_only)
        self.connect_button.pack(side='left',padx=(12,0))
        self.relog_task=None;self.player_lost_since=None;self.relogging=False
        self.auto_relog_var=tk.BooleanVar(value=bool(self.load_options().get('auto_relog')))
        self.relog_button = tk.Checkbutton(footer,text='Reentrar se cair por inatividade',variable=self.auto_relog_var,
                       command=lambda:self.save_option('auto_relog',self.auto_relog_var.get()),
                       bg=BG,fg=TEXT,selectcolor='#1b2c3f',activebackground=BG,activeforeground=TEXT,
                       font=('Segoe UI',9))
        self.relog_button.pack(side='left',padx=(12,0))
        self.start_button=ttk.Button(footer,text='Iniciar ataque',style='Accent.TButton',command=self.start)
        self.start_button.pack(side='right')
        self.stop_button=ttk.Button(footer,text='Parar',state='disabled',command=self.stop);self.stop_button.pack(side='right',padx=(0,10))
        tk.Label(body,textvariable=self.detail,bg=BG,fg=MUTED,anchor='w',wraplength=690,font=('Segoe UI',9)).pack(fill='x',pady=(12,0))
        self.show('combat');root.after(100,self.drain);root.after(500,self.poll)

    def configure_hotkey(self):
        if self.hotkey_dialog is not None:
            self.hotkey_dialog.focus_force()
            return
        dialog=tk.Toplevel(self.root)
        self.hotkey_dialog=dialog
        dialog.title('Tecla para ativar e desativar')
        dialog.transient(self.root)
        dialog.resizable(False,False)
        body=ttk.Frame(dialog,padding=20)
        body.pack(fill='both',expand=True)
        prompt=tk.StringVar(value='Pressione uma tecla. Ela inicia a rotina selecionada e, ao apertar de novo, para.')
        ttk.Label(body,textvariable=prompt).pack(pady=(0,12))
        if self.hotkey_value:
            ttk.Label(body,text=f'Tecla atual: {self.hotkey_value}').pack(pady=(0,12))

        def close_dialog():
            self.hotkey_dialog=None
            dialog.destroy()

        def on_key(event):
            if event.keysym=='Escape':
                close_dialog()
                return 'break'
            try:
                self.hotkey.commands.put(capture_key(event.keycode))
            except ValueError as exc:
                prompt.set(str(exc))
            else:
                close_dialog()
            return 'break'

        def remove():
            self.hotkey.commands.put(None)
            close_dialog()

        ttk.Button(body,text='Cancelar',command=close_dialog).pack(side='right')
        ttk.Button(body,text='Remover tecla',command=remove).pack(side='left')
        dialog.protocol('WM_DELETE_WINDOW',close_dialog)
        dialog.bind('<KeyPress>',lambda event:'break')
        dialog.bind('<KeyRelease>',on_key)
        dialog.grab_set()
        dialog.focus_force()

    def toggle_attack(self):
        if self.closing or self.hotkey_dialog is not None:
            return
        if self.want_running:
            self.stop()
        elif not self.busy and not self.pending_stop:
            self.start()

    def refresh_action_labels(self):
        label={'combat':'Iniciar ataque','quests':'Iniciar missões','gather':'Iniciar coleta'}.get(self.current_page,'Iniciar')
        suffix=f' ({self.hotkey_value})' if self.hotkey_value else ''
        self.start_button.configure(text=label+suffix)
        self.stop_button.configure(text='Parar'+suffix)

    def show(self,page):
        if page not in ('combat', 'quests', 'gather', 'help'):
            return
        for child in self.content.winfo_children():child.destroy()
        if page=='help':
            self.heading.configure(text='Como funciona')
            self.subtitle.configure(text='Ataque automático e missões do rastreador.')
            text=('1. Ataque automático: escolha "Macro do jogo" (o macro configurado no próprio AION 2) ou "Combo de skills" '
                  '(monte a sequência com as skills dos slots 1 a 8 da barra e o tempo de espera de cada uma).\n\n'
                  '2. Missões: mantenha o rastreador visível, atualize a lista e marque as missões que deseja executar.\n\n'
                  '3. Para encerrar o ataque ou as missões, clique em Parar.')
            tk.Label(self.content,text=text,bg=PANEL,fg=TEXT,justify='left',wraplength=650,padx=20,pady=20,font=('Segoe UI',11)).pack(fill='both',expand=True)
            return
        self.current_page=page
        self.desired_task={'combat':'start','quests':'start_quests','gather':'start_gather'}[page]
        self.refresh_action_labels()
        titles={'combat':'Ataque automático','quests':'Missões automáticas','gather':'Coleta automática'}
        subtitles={
            'combat':'O assistente executa o combo e procura outro inimigo após a derrota. O painel informa se o jogo está em segundo plano.',
            'quests':'Seleciona a missão no rastreador, acompanha o deslocamento e ataca os inimigos ao chegar.',
            'gather':'Vai de ponto em ponto coletando, voa até os pontos altos, revida ataques e faz pausas como um jogador.',
        }
        self.heading.configure(text=titles.get(page,'Ataque automático'))
        self.subtitle.configure(text=subtitles.get(page,subtitles['combat']))
        panel=tk.Frame(self.content,bg=PANEL);panel.pack(fill='both',expand=True)
        section={'combat':'Combate e combo','quests':'Diário e objetivos','gather':'Coleta'}.get(page,'Combate e combo')
        tk.Label(panel,text=section,bg=PANEL,fg=GOLD,font=('Segoe UI',12,'bold')).pack(anchor='w',padx=22,pady=(20,12))
        tk.Label(panel,textvariable=self.status,bg=PANEL,fg=TEXT,justify='left',wraplength=650,font=('Segoe UI',12)).pack(anchor='w',padx=22,pady=(0,22))
        for label,variable in (('Macro do jogo',self.macro),('Seu HP',self.health),('Alvo',self.target),('Janela do jogo',self.game_focus)):
            row=tk.Frame(panel,bg=PANEL);row.pack(fill='x',padx=22,pady=7)
            tk.Label(row,text=label,bg=PANEL,fg=MUTED,width=16,anchor='w',font=('Segoe UI',10)).pack(side='left')
            tk.Label(row,textvariable=variable,bg=PANEL,fg=TEXT,anchor='w',font=('Segoe UI',11,'bold')).pack(side='left')
        note={'combat':'Macro do jogo: usa as habilidades e a ordem do macro que você configurou no AION 2, em qualquer tecla.',
              'quests':'Deixe o rastreador de missões visível. A entrega é manual.',
              'gather':'Fique perto dos recursos ao iniciar. O raio do farm é o mesmo da tela de ataque.'}.get(page,'')
        if page == 'gather':
            self.build_gather_settings(panel)
        if page == 'quests':
            box = tk.LabelFrame(panel, text='Missões do rastreador', bg=PANEL, fg=GOLD,
                                font=('Segoe UI', 10, 'bold'), padx=12, pady=5)
            box.pack(fill='x', padx=22, pady=(10, 10))
            toolbar = tk.Frame(box, bg=PANEL)
            toolbar.pack(fill='x')
            ttk.Button(toolbar, text='Atualizar lista', command=self.refresh_quest_list).pack(side='left')
            self.quest_list_status = tk.StringVar(value='Atualize a lista com o rastreador visível.')
            tk.Label(toolbar, textvariable=self.quest_list_status, bg=PANEL, fg=MUTED).pack(side='left', padx=10)
            self.quest_list = tk.Frame(box, bg=PANEL)
            self.quest_list.pack(fill='x')
            self.render_quest_list()
        if page == 'combat':
            opts = self.load_options()
            area_frame = tk.Frame(panel, bg=PANEL)
            area_frame.pack(fill='x', padx=22, pady=(10, 10))

            # Left box: Area and Radius
            geo_box = tk.LabelFrame(area_frame, text='Área e Comportamento', bg=PANEL, fg=GOLD, font=('Segoe UI', 10, 'bold'), padx=12, pady=10)
            geo_box.pack(side='left', fill='both', expand=True, padx=(0, 10))

            radius_row = tk.Frame(geo_box, bg=PANEL)
            radius_row.pack(fill='x')
            tk.Label(radius_row, text='Raio:', bg=PANEL, fg=MUTED, font=('Segoe UI', 9)).pack(side='left')
            self.radius_var = tk.StringVar(value=str(opts.get('circle_radius_m', '50')))
            self.slider(radius_row, self.radius_var, 10, 1000, 5, ' m', self.save_radius)
            tk.Label(geo_box, text='Raio medido a partir de onde você iniciar o ataque.',
                     bg=PANEL, fg=MUTED, font=('Segoe UI', 8)).pack(anchor='w', pady=(2, 0))

            # Right box: Target selection
            target_box_title = 'Alvos de combate'
            target_box = tk.LabelFrame(area_frame, text=target_box_title, bg=PANEL, fg=GOLD, font=('Segoe UI', 10, 'bold'), padx=12, pady=10)
            target_box.pack(side='right', fill='both', expand=True)

            target_field = 'combat_targets'
            saved_targets = [x.strip() for x in opts.get(target_field, '').split(',') if x.strip()]

            default_pool = list(saved_targets)

            self.target_pool = list(default_pool)
            self.target_vars = {}
            self.nearby_targets_set = set()

            list_container = tk.Frame(target_box, bg=PANEL)
            list_container.pack(fill='both', expand=True)
            self.target_canvas = tk.Canvas(list_container, bg=PANEL, highlightthickness=0, height=130)
            target_scroll = ttk.Scrollbar(list_container, orient='vertical', command=self.target_canvas.yview)
            self.chk_frame = tk.Frame(self.target_canvas, bg=PANEL)
            self.chk_frame_id = self.target_canvas.create_window((0, 0), window=self.chk_frame, anchor='nw')
            self.chk_frame.bind('<Configure>', lambda e: self.target_canvas.configure(scrollregion=self.target_canvas.bbox('all')))
            self.target_canvas.bind('<Configure>', lambda e: self.target_canvas.itemconfigure(self.chk_frame_id, width=e.width))
            self.target_canvas.configure(yscrollcommand=target_scroll.set)
            self.target_canvas.pack(side='left', fill='both', expand=True)
            target_scroll.pack(side='right', fill='y')

            for item in self.target_pool:
                var = tk.BooleanVar(value=(item in saved_targets or not saved_targets))
                self.target_vars[item] = var

            self.rebuild_checklist(target_field)

            btn_row = tk.Frame(target_box, bg=PANEL)
            btn_row.pack(fill='x', pady=(6, 0))
            ttk.Button(btn_row, text='Marcar / desmarcar', command=lambda f=target_field: self.toggle_all_targets(f)).pack(side='left', padx=(0, 4))
            ttk.Button(btn_row, text='Atualizar lista', command=lambda: self.refresh_target_list(page)).pack(side='left', padx=(0, 4))
            ttk.Button(btn_row, text='Limpar seleção', command=lambda f=target_field: self.clear_all_targets(f)).pack(side='left')

            self.target_status_var = tk.StringVar(value=f"{sum(1 for v in self.target_vars.values() if v.get())} tipos selecionados. Aguardando leitura atual dos alvos.")
            tk.Label(target_box, textvariable=self.target_status_var, bg=PANEL, fg=MUTED, font=('Segoe UI', 8)).pack(anchor='w', pady=(4, 0))

        if page == 'combat':
            self.build_combo_editor(panel, self.load_options())
        tk.Label(panel,text=note,
            bg=PANEL,fg=MUTED,justify='left',font=('Segoe UI',10)).pack(anchor='w',padx=22,pady=(12,14))

    # --- estilo de ataque: macro do jogo ou combo de skills ---------------------------------
    def build_combo_editor(self, panel, opts):
        box = tk.LabelFrame(panel, text='Estilo de ataque', bg=PANEL, fg=GOLD, font=('Segoe UI', 10, 'bold'), padx=12, pady=8)
        box.pack(fill='x', padx=22, pady=(0, 4))
        self.style_var = tk.StringVar(value=opts.get('combat_style', 'macro'))
        row = tk.Frame(box, bg=PANEL); row.pack(fill='x')
        for value, text in (('macro', 'Macro do jogo (padrão)'), ('combo', 'Combo de skills (eu monto)')):
            tk.Radiobutton(row, text=text, value=value, variable=self.style_var, command=self.save_combo,
                           bg=PANEL, fg=TEXT, selectcolor='#22303d', activebackground=PANEL, activeforeground=GOLD,
                           font=('Segoe UI', 9)).pack(side='left', padx=(0, 16))
        self.combo_rows = []
        self.combo_frame = tk.Frame(box, bg=PANEL); self.combo_frame.pack(fill='x', pady=(6, 0))
        btns = tk.Frame(box, bg=PANEL); btns.pack(fill='x', pady=(4, 0))
        ttk.Button(btns, text='+ Adicionar skill', command=lambda: (self.add_combo_row(1, 1.0), self.save_combo())).pack(side='left', padx=(0, 6))
        tk.Label(btns, text='Slot = posição da skill na barra (1 a 8). Espera = segundos até a próxima. A sequência se repete.',
                 bg=PANEL, fg=MUTED, font=('Segoe UI', 8)).pack(side='left')
        from aion.macro_service import DEFAULT_COMBO, parse_combo
        for slot, wait in parse_combo(opts.get('combat_combo', '')) or DEFAULT_COMBO:
            self.add_combo_row(slot, wait)

    def add_combo_row(self, slot, wait):
        row = tk.Frame(self.combo_frame, bg=PANEL)
        n = len(self.combo_rows); row.grid(row=n // 4, column=n % 4, sticky='w', padx=(0, 18), pady=1)
        lbl = tk.Label(row, text=f'{len(self.combo_rows) + 1}º', bg=PANEL, fg=MUTED, width=3, font=('Segoe UI', 9)); lbl.pack(side='left')
        tk.Label(row, text='Slot', bg=PANEL, fg=MUTED, font=('Segoe UI', 9)).pack(side='left')
        slot_var = tk.StringVar(value=str(slot))
        cb = ttk.Combobox(row, textvariable=slot_var, values=[str(i) for i in range(1, 9)], width=3, state='readonly')
        cb.pack(side='left', padx=(4, 10)); cb.bind('<<ComboboxSelected>>', lambda e: self.save_combo())
        tk.Label(row, text='Espera (s)', bg=PANEL, fg=MUTED, font=('Segoe UI', 9)).pack(side='left')
        wait_var = tk.StringVar(value=f'{wait:g}')
        ent = ttk.Entry(row, textvariable=wait_var, width=5); ent.pack(side='left', padx=(4, 4))
        ent.bind('<FocusOut>', lambda e: self.save_combo()); ent.bind('<Return>', lambda e: self.save_combo())
        item = {'frame': row, 'slot': slot_var, 'wait': wait_var, 'label': lbl}
        def remove():
            row.destroy(); self.combo_rows.remove(item)
            for i, it in enumerate(self.combo_rows):
                it['label'].configure(text=f'{i + 1}º'); it['frame'].grid(row=i // 4, column=i % 4)
            self.save_combo()
        tk.Button(row, text='✕', command=remove, bg=PANEL, fg=MUTED, bd=0, activebackground=PANEL, activeforeground=GOLD, cursor='hand2').pack(side='left')
        self.combo_rows.append(item)

    def save_combo(self):
        if not hasattr(self, 'style_var'): return
        parts = []
        for it in getattr(self, 'combo_rows', []):
            try:
                parts.append(f"{int(it['slot'].get())}:{max(0.1, float(it['wait'].get().replace(',', '.'))):g}")
            except ValueError:
                pass
        self.save_option('combat_combo', ','.join(parts))
        self.save_option('combat_style', self.style_var.get())

    # --- sincronizacao com a versao do jogo ------------------------------------------------
    def sync_version(self):
        if self.pipe is not None and self.last_status.get('running'):
            messagebox.showinfo('Sincronizar', 'Pare a rotina ativa antes de sincronizar.'); return
        if not messagebox.askyesno('Sincronizar versão do jogo',
                'Use depois que o AION 2 atualizar.\n\nO jogo precisa estar aberto (pode estar na tela de personagem ou já logado). '
                'O Windows vai pedir permissão de administrador. Leva até 1 minuto.\n\nContinuar?'):
            return
        self.sync_button.configure(state='disabled', text='Sincronizando…')
        self.status.set('Sincronizando com a versão do jogo… aguarde.')
        def run():
            import sys
            result_path = BASE / 'data' / 'sync_result.json'
            try: result_path.unlink()
            except OSError: pass
            python = Path(sys.executable)
            if python.name.lower() == 'pythonw.exe': python = python.with_name('python.exe')
            args = f"-X utf8 -B \"{BASE / 'sincronizar_versao.py'}\""
            cmd = ['powershell.exe', '-NoProfile', '-Command',
                   f"Start-Process -FilePath '{python}' -ArgumentList '{args}' -WorkingDirectory '{BASE}' -Verb RunAs -WindowStyle Hidden -Wait"]
            try:
                subprocess.run(cmd, cwd=BASE, creationflags=subprocess.CREATE_NO_WINDOW, timeout=600)
                result = json.loads(result_path.read_text('utf-8'))
            except Exception as exc:
                result = {'ok': False, 'message': f'Sincronização não concluída ({exc}). Permita o acesso de administrador e tente de novo.'}
            self.root.after(0, lambda: self.sync_done(result))
        threading.Thread(target=run, daemon=True).start()

    def sync_done(self, result):
        self.sync_button.configure(state='normal', text='Sincronizar versão do jogo')
        msg = result.get('message') or ('Sincronizado.' if result.get('ok') else 'Falha na sincronização.')
        missing = result.get('missing_essential') or []
        if not result.get('ok') and any(isinstance(entry, (list, tuple)) and len(entry) >= 2
                                         and entry[1] == 'macro_start_state' for entry in missing):
            msg = ('A versão atual do AION 2 é incompatível com o acionamento do macro neste assistente. '
                   'Isso afeta o Ataque automático e o combate das Missões. '
                   'A sincronização deixou a configuração intacta.')
        self.status.set(msg)
        (messagebox.showinfo if result.get('ok') else messagebox.showwarning)('Sincronizar versão do jogo', msg)
        if result.get('ok') and result.get('moved') and self.pipe is not None:
            self.status.set(msg + ' Clique em Conectar novamente.')

    def refresh_quest_list(self):
        if self.quest_scan_pending:
            return
        if not self.pipe or not self.last_status.get('connected'):
            self.quest_list_status.set('Conecte ao jogo antes de atualizar.')
            return
        pipe = self.pipe
        self.quest_scan_pending = True
        self.quest_list_status.set('Lendo o rastreador…')

        def scan():
            try:
                from aion.auto_relog import find_game_window
                from aion.quest_tracker import (capture_quest_tracker, find_quest_rows,
                                                quest_row_key, quest_title_preview)
                session = json.loads((BASE / 'data' / 'combat_session.json').read_text('utf-8'))
                if session.get('pipe_name') != pipe:
                    raise RuntimeError('A conexão mudou. Atualize a lista novamente.')
                image, _ = capture_quest_tracker(find_game_window(session['game_pid']))
                rows = {}
                for slot, match in find_quest_rows(image).items():
                    preview = quest_title_preview(image, *match)
                    rows[str(slot)] = preview, quest_row_key(image, *match)
                message = (f'{len(rows)} missões encontradas. Marque as que quer fazer.'
                           if rows else 'Nenhuma missão encontrada. Deixe o rastreador visível.')
            except (ImportError, OSError, RuntimeError, KeyError, ValueError) as exc:
                rows, message = {}, f'Falha ao ler o rastreador: {exc}'
            self.events.put(('quest_list', (pipe, rows, message)))

        threading.Thread(target=scan, daemon=True).start()

    def render_quest_list(self):
        from aion.quest_tracker import same_quest_title

        for child in self.quest_list.winfo_children():
            child.destroy()
        self.quest_vars = {}
        self.quest_images = []
        chosen = self.load_options().get('quest_titles') or {}
        if not self.quest_rows:
            return
        from PIL import ImageTk

        for slot, (preview, key) in sorted(self.quest_rows.items()):
            var = tk.BooleanVar(value=same_quest_title(chosen.get(slot), key))
            self.quest_vars[slot] = var
            photo = ImageTk.PhotoImage(preview)
            self.quest_images.append(photo)
            tk.Checkbutton(self.quest_list, text=f'Missão {slot}  ', image=photo, compound='right',
                           variable=var, command=self.save_quest_selection, bg=PANEL, fg=TEXT,
                           selectcolor='#1b2c3f', activebackground=PANEL, activeforeground=TEXT,
                           font=('Segoe UI', 10)).pack(anchor='w')

    def build_gather_settings(self, panel):
        from aion.gather_policy import load_policy
        opts = self.load_options()
        policy = load_policy(opts)
        box = tk.LabelFrame(panel, text='O que coletar e como', bg=PANEL, fg=GOLD,
                            font=('Segoe UI', 10, 'bold'), padx=12, pady=8)
        box.pack(fill='x', padx=22, pady=(6, 6))
        tk.Label(box, text='Itens para coletar (nenhum marcado = coleta todos):', bg=PANEL, fg=MUTED,
                 font=('Segoe UI', 9)).pack(anchor='w')
        items = tk.Frame(box, bg=PANEL); items.pack(fill='x', pady=(2, 4))
        selected = {x.strip() for x in opts.get('gather_targets', '').split(',') if x.strip()}
        item_vars = {}

        def save_items():
            chosen = [name for name, var in item_vars.items() if var.get()]
            self.save_option('gather_targets', ', '.join(chosen))
        for index, name in enumerate(self.gather_item_names(selected)):
            var = tk.BooleanVar(value=name in selected)
            item_vars[name] = var
            tk.Checkbutton(items, text=name, variable=var, command=save_items, bg=PANEL, fg=TEXT,
                           selectcolor=PANEL, activebackground=PANEL, activeforeground=TEXT,
                           anchor='w').grid(row=index // 4, column=index % 4, sticky='w', padx=(0, 14))
        flags = tk.Frame(box, bg=PANEL); flags.pack(fill='x', pady=2)

        def flag(text, initial, setter):
            var = tk.BooleanVar(value=initial)
            tk.Checkbutton(flags, text=text, variable=var, command=lambda: setter(var.get()), bg=PANEL, fg=TEXT,
                           selectcolor=PANEL, activebackground=PANEL, activeforeground=TEXT).pack(side='left', padx=(0, 14))
        flag('Ir marcando no mapa (M)', bool(opts.get('gather_map_click', True)),
             lambda v: self.save_option('gather_map_click', v))
        flag('Só no chão (não voar)', bool(opts.get('gather_ground_only')),
             lambda v: self.save_option('gather_ground_only', v))
        flag('Revidar quando atacado', policy['fight_back'], lambda v: self.save_gather_policy('fight_back', v))
        flag('Pausas programadas', policy['break_enabled'], lambda v: self.save_gather_policy('break_enabled', v))
        route_row = tk.Frame(box, bg=PANEL); route_row.pack(fill='x', pady=(6, 2))
        tk.Label(route_row, text='Rota ativa:', bg=PANEL, fg=MUTED, font=('Segoe UI', 9)).pack(side='left')
        self.gather_route_var = tk.StringVar(value=opts.get('gather_route') or 'Nenhuma (pontos vistos)')
        self.gather_route_box = ttk.Combobox(route_row, textvariable=self.gather_route_var, state='readonly', width=26)
        self.gather_route_box.pack(side='left', padx=6)
        self.gather_route_box.bind('<<ComboboxSelected>>', lambda e: self.save_option(
            'gather_route', None if self.gather_route_var.get().startswith('Nenhuma') else self.gather_route_var.get()))
        self.refresh_route_choices()
        ttk.Button(route_row, text='Importar zona…', command=self.open_zone_import).pack(side='left', padx=4)
        ttk.Button(route_row, text='Ver nós…', command=self.open_nodes_window).pack(side='left', padx=4)
        tk.Label(route_row, text='Ficar a até', bg=PANEL, fg=MUTED, font=('Segoe UI', 9)).pack(side='left', padx=(14, 4))
        radius_var = tk.StringVar(value=f"{float(opts.get('gather_radius_m', 300)):g}")
        radius_spin = tk.Spinbox(route_row, from_=20, to=5000, increment=50, textvariable=radius_var, width=6,
                                 bg='#1b2c3f', fg=TEXT, buttonbackground=PANEL, insertbackground=TEXT, relief='flat')
        radius_var.set(f"{float(opts.get('gather_radius_m', 300)):g}")
        radius_spin.pack(side='left')

        def save_radius(_event=None):
            try:
                self.save_option('gather_radius_m', max(20.0, min(5000.0, float(radius_var.get().replace(',', '.')))))
            except ValueError:
                pass
        radius_spin.configure(command=save_radius)
        radius_spin.bind('<FocusOut>', save_radius)
        tk.Label(route_row, text='m do início', bg=PANEL, fg=MUTED, font=('Segoe UI', 9)).pack(side='left', padx=4)
        grid = tk.Frame(box, bg=PANEL); grid.pack(fill='x', pady=(6, 0))
        # (rótulo, chave da política, opção avulsa, multiplicador, mín, máx, valor mostrado, passo)
        fields = (
            ('Voar com estamina a partir de (%)', None, 'flight_min_stamina_pct', 1, 0, 100,
             float(opts.get('flight_min_stamina_pct', 70)), 5),
            ('Pausa entre pontos, mín. (s)', 'interval_min_s', None, 1, 0, 60, policy['interval_min_s'], 0.5),
            ('Pausa entre pontos, máx. (s)', 'interval_max_s', None, 1, 0, 60, policy['interval_max_s'], 0.5),
            ('Descanso do ponto coletado (min)', 'node_rest_s', None, 60, 0, 120, policy['node_rest_s'] / 60, 1),
            ('Tempo máximo de viagem (s)', 'travel_max_s', None, 1, 10, 600, policy['travel_max_s'], 5),
            ('Largar ponto após N tentativas', 'drop_after', None, 1, 1, 20, policy['drop_after'], 1),
            ('Falhas seguidas antes de esperar', 'fail_limit', None, 1, 1, 100, policy['fail_limit'], 1),
            ('Espera após muitas falhas (min)', 'fail_wait_s', None, 60, 0, 120, policy['fail_wait_s'] / 60, 1),
            ('Reiniciar se travado por (min)', 'stall_after_s', None, 60, 1, 120, policy['stall_after_s'] / 60, 1),
            ('Pausa a cada (min)', 'break_every_s', None, 60, 5, 1440, policy['break_every_s'] / 60, 5),
            ('Duração da pausa (min)', 'break_for_s', None, 60, 0, 120, policy['break_for_s'] / 60, 1),
        )
        for index, (label, key, option, scale, low, high, value, step) in enumerate(fields):
            r, c = divmod(index, 2)
            tk.Label(grid, text=label, bg=PANEL, fg=MUTED, font=('Segoe UI', 9), anchor='w').grid(
                row=r, column=c * 2, sticky='w', padx=(0, 6), pady=2)
            var = tk.StringVar(value=f'{value:g}')
            spin = tk.Spinbox(grid, from_=low, to=high, increment=step, textvariable=var, width=6,
                              bg='#1b2c3f', fg=TEXT, buttonbackground=PANEL, insertbackground=TEXT, relief='flat')
            var.set(f'{value:g}')
            spin.grid(row=r, column=c * 2 + 1, sticky='w', padx=(0, 18), pady=2)

            def save(_event=None, var=var, key=key, option=option, scale=scale, low=low, high=high):
                try:
                    number = max(low, min(high, float(var.get().replace(',', '.'))))
                except ValueError:
                    return
                if option:
                    self.save_option(option, number)
                else:
                    self.save_gather_policy(key, number * scale)
            spin.configure(command=save)
            spin.bind('<FocusOut>', save)
            spin.bind('<Return>', save)
        tk.Label(box, text='As mudanças valem na próxima vez que iniciar a coleta. Pausas e tempos variam um pouco a cada vez.',
                 bg=PANEL, fg=MUTED, font=('Segoe UI', 8)).pack(anchor='w', pady=(6, 0))

    def node_memory(self):
        from aion.gather_memory import NodeMemory
        return NodeMemory(BASE / 'data' / 'gather_known_nodes.json')

    def refresh_route_choices(self):
        routes = sorted({route for (_scope, route) in self.node_memory().routes()})
        box = getattr(self, 'gather_route_box', None)
        if box is not None and box.winfo_exists():
            box.configure(values=['Nenhuma (pontos vistos)'] + routes)

    def open_zone_import(self):
        from aion.zone_catalog import ZoneCatalog, import_zone
        try:
            catalog, source = ZoneCatalog.load(BASE)
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror('Importar zona', str(exc), parent=self.root)
            return
        win = tk.Toplevel(self.root); win.title('Importar zona'); win.configure(bg=PANEL); win.transient(self.root)
        zones = catalog.zones()
        tk.Label(win, text='Zona:', bg=PANEL, fg=TEXT).grid(row=0, column=0, sticky='w', padx=12, pady=(12, 4))
        zone_var = tk.StringVar()
        zone_box = ttk.Combobox(win, textvariable=zone_var, state='readonly', width=34,
                                values=[f'{name} ({count})' for _id, name, count in zones])
        zone_box.grid(row=0, column=1, sticky='w', padx=12, pady=(12, 4))
        tk.Label(win, text='Recurso:', bg=PANEL, fg=TEXT).grid(row=1, column=0, sticky='nw', padx=12)
        listbox = tk.Listbox(win, height=10, width=40, bg='#1b2c3f', fg=TEXT, selectbackground=GOLD,
                             exportselection=False)
        listbox.grid(row=1, column=1, sticky='w', padx=12)
        info = tk.StringVar(value='Escolha a zona e o recurso.')
        tk.Label(win, textvariable=info, bg=PANEL, fg=MUTED, wraplength=380, justify='left').grid(
            row=2, column=0, columnspan=2, sticky='w', padx=12, pady=8)
        state = {'resources': []}

        def zone_changed(_event=None):
            index = zone_box.current()
            if index < 0:
                return
            state['resources'] = catalog.resources(zones[index][0])
            listbox.delete(0, 'end')
            for name, count in state['resources']:
                listbox.insert('end', f'{name} ({count})')

        def resource_changed(_event=None):
            sel = listbox.curselection()
            if sel:
                info.set(f'Selecionados: {state["resources"][sel[0]][1]} pontos. Eles viram uma rota; '
                         'a altura de cada ponto é lida do jogo quando o recurso aparece.')

        def do_import():
            zi, sel = zone_box.current(), listbox.curselection()
            if zi < 0 or not sel:
                info.set('Escolha a zona e o recurso.'); return
            resource = state['resources'][sel[0]][0]
            memory = self.node_memory()
            added = import_zone(memory, catalog, zones[zi][0], resource)
            self.save_option('gather_route', resource)
            if hasattr(self, 'gather_route_var'):
                self.gather_route_var.set(resource)
            self.refresh_route_choices()
            messagebox.showinfo('Importar zona', f'Rota "{resource}" pronta: {added} ponto(s) novo(s). '
                                f'Ela já está ativa na coleta.', parent=win)
            win.destroy()
        zone_box.bind('<<ComboboxSelected>>', zone_changed)
        listbox.bind('<<ListboxSelect>>', resource_changed)
        if zones:
            zone_box.current(0); zone_changed()
        buttons = tk.Frame(win, bg=PANEL); buttons.grid(row=3, column=0, columnspan=2, sticky='e', padx=12, pady=(0, 12))
        ttk.Button(buttons, text='Importar', command=do_import).pack(side='left', padx=4)
        ttk.Button(buttons, text='Cancelar', command=win.destroy).pack(side='left', padx=4)

    def open_nodes_window(self):
        import time as _time
        memory = self.node_memory()
        win = tk.Toplevel(self.root); win.title('Nós de coleta'); win.configure(bg=PANEL); win.transient(self.root)
        top = tk.Frame(win, bg=PANEL); top.pack(fill='x', padx=12, pady=(12, 6))
        routes = sorted(memory.routes().items(), key=lambda kv: kv[0][1])
        choices = [f'{route} ({count})' for (_scope, route), count in routes] or ['(nenhuma rota importada)']
        tk.Label(top, text='Rota:', bg=PANEL, fg=TEXT).pack(side='left')
        route_var = tk.StringVar(value=choices[0])
        box = ttk.Combobox(top, textvariable=route_var, values=choices, state='readonly', width=30)
        box.pack(side='left', padx=6)
        columns = ('no', 'recurso', 'no_ar', 'coletado', 'ultima', 'descanso')
        tree = ttk.Treeview(win, columns=columns, show='headings', height=16)
        for col, title, width in zip(columns, ('Nó', 'Recurso', 'No ar', 'Coletado', 'Última', 'Descanso'),
                                     (60, 120, 60, 80, 130, 90)):
            tree.heading(col, text=title); tree.column(col, width=width, anchor='w')
        tree.pack(fill='both', expand=True, padx=12)

        def fill(_event=None):
            tree.delete(*tree.get_children())
            if not routes:
                return
            (scope, route), _count = routes[box.current()]
            now = _time.time()
            for number, (_key, e) in enumerate(memory.route_nodes(scope, route), 1):
                z = e['pos'][2]
                air = '?' if z is None else '—'
                last = _time.strftime('%d/%m %H:%M', _time.localtime(e['last'])) if e.get('last') else 'nunca'
                rest = 'pronto' if e.get('rest_until', 0) <= now else f"{(e['rest_until'] - now) / 60:.0f} min"
                tree.insert('', 'end', values=(number, e['name'], air, f"{e.get('gathered', 0)}×", last, rest))

        def remove():
            if not routes:
                return
            (scope, route), _count = routes[box.current()]
            if messagebox.askyesno('Remover rota', f'Remover a rota "{route}" e seus pontos?', parent=win):
                memory.remove_route(scope, route); memory.save(force=True)
                if self.load_options().get('gather_route') == route:
                    self.save_option('gather_route', None)
                    if hasattr(self, 'gather_route_var'):
                        self.gather_route_var.set('Nenhuma (pontos vistos)')
                self.refresh_route_choices(); win.destroy()
        box.bind('<<ComboboxSelected>>', fill)
        if routes:
            box.current(0)
        fill()
        bottom = tk.Frame(win, bg=PANEL); bottom.pack(fill='x', padx=12, pady=10)
        ttk.Button(bottom, text='Remover rota', command=remove).pack(side='left')
        ttk.Button(bottom, text='Fechar', command=win.destroy).pack(side='right')

    def gather_item_names(self, selected=()):
        """Itens conhecidos: tabela de nomes + o que já foi visto no jogo + o que está marcado."""
        from aion.friendly_names import GATHER_NAME_MAP
        names = set(GATHER_NAME_MAP.values()) | set(selected)
        try:
            memory = json.loads((BASE / 'data' / 'gather_known_nodes.json').read_text('utf-8'))
            for nodes in memory.values():
                names.update(entry.get('name') for entry in nodes.values() if entry.get('name'))
        except (OSError, ValueError, AttributeError):
            pass
        try:
            debug = json.loads((BASE / 'data' / 'gather_debug.json').read_text('utf-8'))
            names.update(t.get('friendly') for t in debug.get('targets', ()) if t.get('friendly'))
        except (OSError, ValueError, AttributeError):
            pass
        return sorted(n for n in names if n and n != 'Recurso')

    def save_gather_policy(self, key, value):
        current = self.load_options().get('gather_policy')
        current = dict(current) if isinstance(current, dict) else {}
        current[key] = value
        self.save_option('gather_policy', current)

    def save_quest_selection(self):
        self.save_option('quest_titles', {slot: self.quest_rows[slot][1]
                                         for slot, var in self.quest_vars.items() if var.get()})

    def load_options(self):
        p = BASE / 'data' / 'profile.json'
        if p.is_file():
            try:
                return json.loads(p.read_text(encoding='utf-8')).get('options', {})
            except Exception:
                pass
        return {}

    def save_option(self, key, value):
        self.save_options({key: value})

    def save_options(self, values):
        p = BASE / 'data' / 'profile.json'
        data = {'schema': 1, 'options': {}}
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding='utf-8'))
            except Exception:
                pass
        data.setdefault('options', {}).update(values)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')

    def slider(self, parent, var, low, high, step, unit, on_save):
        """Barra deslizante ligada a uma StringVar (o valor salvo continua numerico)."""
        try: start = float(str(var.get()).replace('%', '').strip())
        except ValueError: start = low
        start = max(low, min(high, round(start / step) * step))
        shown = tk.StringVar(value=f'{start:g}{unit}')
        var.set(f'{start:g}')
        def moved(value):
            v = max(low, min(high, round(float(value) / step) * step))
            var.set(f'{v:g}'); shown.set(f'{v:g}{unit}')
        scale = tk.Scale(parent, from_=low, to=high, resolution=step, orient='horizontal', showvalue=False,
                         length=220, command=moved, bg=PANEL, fg=TEXT, troughcolor='#1b2c3f', activebackground=GOLD,
                         highlightthickness=0, bd=0, sliderlength=18)
        scale.set(start); scale.pack(side='left', padx=8)
        scale.bind('<ButtonRelease-1>', lambda e: on_save())
        scale.bind('<KeyRelease>', lambda e: on_save())
        tk.Label(parent, textvariable=shown, bg=PANEL, fg=GOLD, width=7, anchor='w', font=('Segoe UI', 10, 'bold')).pack(side='left')
        return scale

    def save_radius(self):
        if hasattr(self, 'radius_var'):
            val = self.radius_var.get().strip()
            try:
                r = float(val)
                self.save_option('circle_radius_m', r)
            except ValueError:
                pass

    def save_target_selection(self, field):
        if hasattr(self, 'target_vars'):
            selected = [name for name, var in self.target_vars.items() if var.get()]
            self.save_option(field, ', '.join(selected))

    def toggle_all_targets(self, field):
        if hasattr(self, 'target_vars'):
            all_checked = all(var.get() for var in self.target_vars.values())
            for var in self.target_vars.values():
                var.set(not all_checked)
            self.save_target_selection(field)
            self.update_target_status(field)

    def clear_all_targets(self, field):
        if hasattr(self, 'target_vars'):
            for var in self.target_vars.values():
                var.set(False)
            self.save_target_selection(field)
            self.update_target_status(field)

    def on_target_toggle(self, field):
        self.save_target_selection(field)
        self.update_target_status(field)

    def update_target_status(self, field):
        if hasattr(self, 'target_status_var') and hasattr(self, 'target_vars'):
            selected_count = sum(1 for v in self.target_vars.values() if v.get())
            near_count = len(self.nearby_targets_set) if hasattr(self, 'nearby_targets_set') else 0
            radius = self.radius_var.get() if hasattr(self, 'radius_var') else '50'
            self.target_status_var.set(
                f"{selected_count} selecionados. {near_count} encontrados nas proximidades (raio {radius}m)."
            )

    def refresh_target_list(self, page):
        self.save_radius()
        if not self.pipe or not self.last_status.get('connected'):
            if hasattr(self, 'target_status_var'):
                message = ('Aguarde a validação da conexão com o jogo.'
                           if self.last_status.get('state') == 'initializing'
                           else 'Conecte ao jogo para escanear os alvos da região.')
                self.target_status_var.set(message)
            return
        if self.active_target_scan is not None:
            if hasattr(self, 'target_status_var'):
                self.target_status_var.set('Aguarde a busca de alvos em andamento.')
            return
        self.active_target_scan = (self.pipe, page)
        self.pending_scan_page = page
        if hasattr(self, 'target_status_var'):
            self.target_status_var.set('Escaneando região com base no raio configurado...')

    def poll_target_scan(self, pipe, page):
        task = 'scan_mobs'
        try:
            data = request(pipe, task)
        except (OSError, ValueError, RuntimeError) as exc:
            data = {'scan_error': str(exc)}
        return 'scan_result', (pipe, page, data)

    def finish_target_scan(self, value):
        pipe, page, data = value
        if self.active_target_scan != (pipe, page) or self.pipe != pipe:
            return
        if data.get('pending'):
            def queue_poll():
                if self.active_target_scan == (pipe, page) and self.pipe == pipe:
                    self.pending_scan_page = page
            self.root.after(650, queue_poll)
            return
        self.active_target_scan = None
        if self.current_page != page:
            return
        if 'scan_error' in data:
            self.target_status_var.set(f'Falha ao atualizar a lista. {data["scan_error"]}')
            return
        self.apply_scan_result((data, page))

    def apply_scan_result(self, result_tuple):
        data, page = result_tuple
        if page != self.current_page or not hasattr(self, 'chk_frame'):
            return
        field = 'combat_targets'
        new_items = data.get('monsters', [])
        self.nearby_targets_set = set(new_items)
        if new_items:
            old_vars = getattr(self, 'target_vars', {})
            kept = [i for i, v in old_vars.items() if v.get() and i not in new_items]
            self.target_pool = list(new_items) + kept
            self.target_vars = {}
            for item in self.target_pool:
                val = old_vars[item].get() if item in old_vars else True
                self.target_vars[item] = tk.BooleanVar(value=val)
        self.rebuild_checklist(field)
        selected_count = sum(1 for v in self.target_vars.values() if v.get())
        radius = self.radius_var.get() if hasattr(self, 'radius_var') else '50'
        if hasattr(self, 'target_status_var'):
            if new_items:
                self.target_status_var.set(
                    f"{selected_count} selecionados. {len(new_items)} encontrados na região (raio {radius}m)."
                )
            else:
                self.target_status_var.set(
                    f"Nenhum alvo encontrado na região (raio {radius}m). Aumente o raio ou aproxime-se."
                )
        self.save_target_selection(field)

    def rebuild_checklist(self, field):
        if not hasattr(self, 'chk_frame'):
            return
        for child in self.chk_frame.winfo_children():
            child.destroy()
        for item in self.target_pool:
            var = self.target_vars.get(item)
            if var is None:
                var = tk.BooleanVar(value=True)
                self.target_vars[item] = var
            is_near = item in self.nearby_targets_set
            tag = "nas proximidades" if is_near else "fora das proximidades agora"
            label = monster_display_label(item) if field == 'combat_targets' else item
            text = f"{label} · {tag}"
            chk = ttk.Checkbutton(self.chk_frame, text=text, variable=var,
                                  command=lambda f=field: self.on_target_toggle(f))
            chk.pack(anchor='w', pady=2)

    def job(self,callback,*,error_kind='error'):
        if self.busy:return False
        self.busy=True
        def run():
            try:self.events.put(callback())
            except (OSError,ValueError,RuntimeError) as exc:self.events.put((error_kind,str(exc)))
            finally:self.events.put(('job_done',None))
        threading.Thread(target=run,daemon=True).start();return True

    def start(self):
        if self.busy or self.pending_stop or self.want_running or self.last_status.get('running'):
            return
        if self.current_page == 'quests':
            if self.quest_scan_pending or not any(var.get() for var in self.quest_vars.values()):
                self.quest_list_status.set('Atualize a lista e marque pelo menos uma missão.')
                return
            self.save_quest_selection()
        if self.current_page == 'combat':
            self.save_radius()
            self.save_combo()
        self.requested_task = self.desired_task
        self.want_running=True;self.pending_stop=False
        self.start_button.configure(state='disabled');self.stop_button.configure(state='normal');self.detail.set('')
        if self.pipe is not None and self.last_status.get('state')!='error':
            self.pending_start=True
            return
        self.connect()

    def connect_only(self):
        if not self.busy and (self.pipe is None or self.last_status.get('state')=='error'):
            self.connect()

    def connect(self):
        self.connect_button.configure(state='disabled')
        self.pending_scan_page = None
        self.active_target_scan = None
        self.pipe=None;self.last_status={};self.cancel_connect.clear();token=uuid.uuid4().hex
        self.badge.configure(text='Conectando…');self.status.set('Validando o jogo. Aguarde a confirmação do Windows, se aparecer.')
        def connect():
            connection = self.open_combat_connection(token)
            return ('connected', connection) if connection else ('cancelled', None)
        self.job(connect)

    def open_combat_connection(self, token):
        data = BASE / 'data'
        data.mkdir(exist_ok=True)
        with (data / 'combat_launcher.log').open('w', encoding='utf-8') as log:
            child = subprocess.Popen(
                ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                 str(BASE / 'IniciarCombate.ps1'), '-Token', token],
                cwd=BASE, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW, env=bot_env(),
            )
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline and not self.cancel_connect.is_set():
                status = None
                try:
                    state = json.loads((data / 'combat_session.json').read_text(encoding='utf-8'))
                    if state.get('token') == token:
                        status = request(state['pipe_name'], 'status')
                except (OSError, ValueError, RuntimeError, KeyError):
                    pass
                if status is not None:
                    return state['pipe_name'], status
                if child.poll() not in (None, 0):
                    raise RuntimeError('Abra o AION 2, entre no personagem e permita a conexão como administrador.')
                time.sleep(.2)
        if self.cancel_connect.is_set():
            return None
        raise RuntimeError('A conexão não foi concluída. Confirme a permissão do Windows e tente novamente.')

    def stop(self):
        self.want_running=False;self.pending_start=False;self.relog_task=None;self.player_lost_since=None
        if self.pipe is None:
            self.cancel_connect.set();self.status.set('Conexão cancelada. Nenhuma rotina foi iniciada.');return
        self.pending_stop=True;self.status.set('Encerrando a rotina…')

    def update_icon(self, active):
        if active==self.active_icon:
            return
        name='AtaqueAutomaticoAtivo.ico' if active else 'AtaqueAutomatico.ico'
        icon=BASE/name
        if icon.is_file():
            self.root.iconbitmap(str(icon))
            self.active_icon=active
            try:
                set_overlay(self.root.winfo_id(),icon if active else None)
            except OSError:
                pass

    def apply_status(self,value):
        self.last_status=value
        if value.get('running') and value.get('player_maximum'):
            self.relog_task = {'combat': 'start', 'quests': 'start_quests', 'gathering': 'start_gather'}.get(value.get('routine'))
            self.player_lost_since = None
        if (value.get('requested_running') is False and value.get('state')=='stopped'
                and not self.pending_start and not self.busy):
            self.want_running=False
        # Parada normal ou erro de leitura com o jogo ainda conectado nao e queda:
        # nao reentrar/religar sozinho nesses casos.
        if value.get('state')=='stopped' or (value.get('state')=='error' and value.get('player_maximum')):
            self.relog_task=None;self.player_lost_since=None
        self.status.set(value.get('message',''))
        foreground = value.get('window_foreground') if value.get('connected') else None
        self.game_focus.set('Em primeiro plano' if foreground is True else
                            'Em segundo plano' if foreground is False else '—')
        self.badge.configure(text='Conectado ao jogo' if value.get('connected') else ('Validando conexão…' if value.get('state')=='initializing' else 'Desconectado'))
        self.macro.set('Ativo' if value.get('macro_active') is True else ('Desligado' if value.get('macro_active') is False else '—'))
        if 'player_health' in value:self.health.set(f"{value['player_health']:,} / {value['player_maximum']:,}".replace(',','.'))
        self.target.set(monster_display_label(value.get('target_label') or 'Nenhum alvo confirmado'))
        if value.get('detail'):
            try:
                (BASE/'data').mkdir(exist_ok=True)
                (BASE/'data/last_error.log').write_text(value['detail'],encoding='utf-8')
            except OSError:pass
            self.detail.set('Clique em Iniciar para reconectar.')
        else:self.detail.set('')
        running=value.get('running',False)
        self.update_icon(bool(running))
        self.connect_button.configure(state='disabled' if self.pipe and value.get('state')!='error' else 'normal')
        preparing=value.get('state')=='initializing' and self.want_running
        self.start_button.configure(state='disabled' if running or preparing or self.want_running or self.busy else 'normal')
        self.stop_button.configure(state='normal' if running or preparing or self.want_running else 'disabled')
        if value.get('state')=='error':self.want_running=False

    def drain(self):
        while True:
            try:kind,value=self.events.get_nowait()
            except queue.Empty:break
            if kind=='hotkey_toggle':
                self.toggle_attack()
            elif kind=='hotkey_saved':
                self.hotkey_value=value[0] if value else ''
                self.refresh_action_labels()
                try:
                    self.hotkey_path.parent.mkdir(exist_ok=True)
                    self.hotkey_path.write_text(json.dumps(self.hotkey_value),encoding='utf-8')
                except OSError:
                    messagebox.showwarning('Atalho', 'O atalho funciona, mas não pôde ser salvo.',parent=self.root)
            elif kind=='hotkey_error':
                messagebox.showwarning('Atalho indisponível',f'O Windows não liberou {value}. Escolha outra combinação.',parent=self.root)
            elif kind=='job_done':
                self.busy=False
                if self.last_status:self.apply_status(self.last_status)
            elif kind=='connected':
                self.pipe,status=value
                if self.want_running:self.pending_start=True
                self.apply_status(status)
            elif kind=='status':self.apply_status(value)
            elif kind=='relog_msg':
                self.status.set(value)
            elif kind=='relog_done':
                self.relogging=False;self.player_lost_since=time.monotonic()+40   # carencia antes de tentar de novo
                if self.relog_task:
                    self.requested_task=self.relog_task;self.want_running=True
                    self.start_button.configure(state='disabled');self.stop_button.configure(state='normal')
                    if self.pipe is not None and self.last_status.get('state')!='error':self.pending_start=True
                    elif not self.busy:self.connect()
            elif kind=='scan_result':
                self.finish_target_scan(value)
            elif kind=='quest_list':
                self.quest_scan_pending = False
                pipe, rows, message = value
                if self.pipe == pipe:
                    self.quest_rows = rows
                    if self.current_page == 'quests':
                        self.render_quest_list()
                        self.quest_list_status.set(message)
            elif kind=='cancelled':
                self.start_button.configure(state='normal');self.stop_button.configure(state='disabled')
            elif kind=='error':
                self.game_focus.set('—')
                self.update_icon(False)
                self.want_running=False;self.pipe=None;self.last_status={};self.badge.configure(text='Desconectado');self.status.set(value)
                self.start_button.configure(state='normal');self.stop_button.configure(state='disabled')
        if not self.closing:self.root.after(100,self.drain)

    def check_relog(self):
        if self.relogging or not self.relog_task or not self.auto_relog_var.get():
            return
        st=self.last_status
        lost=self.pipe is None or st.get('state')=='error' or not st.get('player_maximum')
        if not lost:
            self.player_lost_since=None;return
        now=time.monotonic()
        if self.player_lost_since is None:
            self.player_lost_since=now;return
        if now-self.player_lost_since<20:
            return
        try:
            pid=int(json.loads((BASE/'data'/'combat_session.json').read_text('utf-8'))['game_pid'])
        except (OSError,ValueError,KeyError):
            return
        self.relogging=True
        def run():
            from aion.auto_relog import relog
            try:
                relog(pid,log=lambda m:self.events.put(('relog_msg',m)),
                      cancelled=lambda:self.closing or self.relog_task is None)
            except Exception as exc:
                self.events.put(('relog_msg',f'Falha ao reentrar: {exc}'))
            self.events.put(('relog_done',None))
        threading.Thread(target=run,daemon=True).start()

    def poll(self):
        if self.closing:return
        self.check_relog()
        if self.pipe is not None and not self.busy:
            if self.pending_stop:
                self.pending_stop=False;self.job(lambda:('status',request(self.pipe,'stop')))
            elif self.pending_start and self.want_running:
                task=self.requested_task
                self.pending_start=False;self.job(lambda:('status',request(self.pipe,task)))
            elif self.pending_scan_page is not None:
                page = self.pending_scan_page
                self.pending_scan_page = None
                pipe = self.pipe
                self.job(lambda: self.poll_target_scan(pipe, page))
            else:self.job(lambda:('status',request(self.pipe,'status')))
        elif self.pipe is None and not self.busy and not self.want_running:
            self.start_button.configure(state='normal');self.stop_button.configure(state='disabled')
            self.connect_button.configure(state='normal')
        self.root.after(400,self.poll)

    def close(self):
        if self.closing:return
        self.closing=True;self.want_running=False;self.cancel_connect.set()
        self.hotkey.close()
        if self.pipe is None:self.root.destroy();return
        finished=threading.Event();name=self.pipe
        def shutdown():
            try:request(name,'shutdown')
            except (OSError,ValueError,RuntimeError):pass
            finally:finished.set()
        threading.Thread(target=shutdown,daemon=True).start();deadline=time.monotonic()+6
        def wait():
            if finished.is_set() or time.monotonic()>=deadline:self.root.destroy()
            else:self.root.after(50,wait)
        wait()


if __name__=='__main__':
    try:
        root=tk.Tk()
        icon=Path(__file__).resolve().with_name('AtaqueAutomatico.ico')
        if icon.is_file():
            root.iconbitmap(default=str(icon))
        App(root)
        root.mainloop()
    except Exception:
        import traceback,ctypes
        folder=BASE/'data';folder.mkdir(exist_ok=True)
        (folder/'last_error.log').write_text(traceback.format_exc(),encoding='utf-8')
        ctypes.windll.user32.MessageBoxW(None,'Não foi possível abrir o painel. Os detalhes foram salvos em data/last_error.log.',
                                       'AION 2 — erro ao iniciar',0x10)
