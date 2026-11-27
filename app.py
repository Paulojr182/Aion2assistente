"""Run with Python 3.12+. New application, separate from the original bot."""
from pathlib import Path
import json
import sys
import tkinter as tk
from tkinter import ttk, messagebox
from aion.profiles import Profiles

ROOT = Path(__file__).resolve().parent
PAGES = [
    ('overview', 'Visão geral'), ('quests', 'Missões'), ('combat', 'Auto farm'),
    ('gathering', 'Coleta'), ('feathers', 'Penas'), ('semi_manual', 'Semi manual'),
    ('auto_attack', 'Ataque automático'), ('skills', 'Combate e habilidades'),
    ('inventory', 'Suprimentos'), ('accounts', 'Rodízio'),
    ('advanced', 'Preferências'), ('diagnostics', 'Suporte e versão'),
]
BG, PANEL, TEXT, GOLD = '#0b1119', '#121e2b', '#e4edf7', '#e8be71'


class App:
    def __init__(self, root):
        self.root = root
        self.store = Profiles(ROOT / 'data')
        self.profile = self.store.load()
        self.fields = {}
        self.current = None
        self.schema = json.loads((ROOT / 'options.json').read_text(encoding='utf-8'))
        root.title('Aion — reconstrução independente')
        root.geometry('1180x780')
        root.minsize(900, 620)
        root.configure(bg=BG)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', background=PANEL, foreground=TEXT, fieldbackground='#1b2c3f')
        style.configure('TButton', padding=(12, 9), borderwidth=0)
        style.map('TButton', background=[('active', '#283c51')])
        style.configure('TEntry', padding=7, insertcolor=TEXT)
        style.configure('TCheckbutton', padding=7)
        rail = tk.Frame(root, bg='#101923', width=220)
        rail.pack(side='left', fill='y')
        rail.pack_propagate(False)
        tk.Label(rail, text='AION', bg='#101923', fg=GOLD,
                 font=('Segoe UI', 26, 'bold')).pack(anchor='w', padx=23, pady=(25, 0))
        tk.Label(rail, text='Reconstrução independente', bg='#101923', fg=TEXT,
                 font=('Segoe UI', 9)).pack(anchor='w', padx=23, pady=(4, 22))
        self.navigation = {}
        for key, title in PAGES:
            button = ttk.Button(rail, text=title, command=lambda k=key: self.show(k))
            button.pack(fill='x', padx=12, pady=2)
            self.navigation[key] = button
        body = tk.Frame(root, bg=BG)
        body.pack(side='left', expand=True, fill='both', padx=26, pady=20)
        tk.Label(body, text='Sem integração com o jogo', bg=BG, fg=GOLD,
                 font=('Segoe UI', 10, 'bold')).pack(anchor='w', pady=(0, 18))
        self.heading = tk.Label(body, bg=BG, fg=TEXT, font=('Segoe UI', 25, 'bold'))
        self.heading.pack(anchor='w')
        self.description = tk.Label(body, bg=BG, fg='#a7bdd3', justify='left',
                                    wraplength=780, font=('Segoe UI', 10))
        self.description.pack(anchor='w', pady=(8, 18))
        self.canvas = tk.Canvas(body, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient='vertical', command=self.canvas.yview)
        scrollbar.pack(side='right', fill='y')
        self.canvas.pack(expand=True, fill='both')
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.content = tk.Frame(self.canvas, bg=BG)
        self.content_id = self.canvas.create_window((0, 0), window=self.content, anchor='nw')
        self.content.bind('<Configure>', lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>', lambda e: self.canvas.itemconfigure(self.content_id, width=e.width))
        footer = tk.Frame(body, bg=BG)
        footer.pack(fill='x', pady=(14, 0))
        ttk.Button(footer, text='Salvar configurações', command=self.save).pack(side='left')
        self.saved = tk.Label(footer, bg=BG, fg='#a7bdd3', text='')
        self.saved.pack(side='left', padx=15)
        ttk.Button(footer, text='Iniciar rotina', state='disabled').pack(side='right')
        self.show('overview')

    def text(self, value, color=TEXT):
        tk.Label(self.content, text=value, bg=BG, fg=color, justify='left',
                 wraplength=760, font=('Segoe UI', 11)).pack(anchor='w', pady=10)

    def collect(self):
        result = dict(self.profile)
        result['options'] = dict(self.profile['options'])
        for key, (variable, kind) in self.fields.items():
            value = variable.get()
            if kind == 'int' and value.strip():
                value = int(value)
            elif kind == 'number' and value.strip():
                value = float(value)
            result['options'][key] = value
        if hasattr(self, 'macro'):
            key = self.macro.get().strip()
            if not key:
                raise ValueError('Informe a tecla do macro.')
            result['macro_key'] = key
        return result

    def save(self):
        try:
            candidate = self.collect()
            for option in self.schema:
                value = candidate['options'].get(option['key'])
                if value is None or value == '':
                    continue
                if option.get('minimum') is not None and value < option['minimum']:
                    raise ValueError(f"{option['label_pt']}: abaixo do mínimo.")
                if option.get('maximum') is not None and value > option['maximum']:
                    raise ValueError(f"{option['label_pt']}: acima do máximo.")
            self.store.save(candidate)
            self.profile = candidate
            self.saved.configure(text='Configurações salvas')
            return True
        except (ValueError, OSError) as exc:
            messagebox.showerror('Não foi possível salvar', str(exc), parent=self.root)
            return False

    def show(self, key):
        if self.current is not None:
            try:
                self.profile = self.collect()
            except ValueError as exc:
                if '--check-ui' in sys.argv:
                    raise
                messagebox.showerror('Confira os campos', str(exc), parent=self.root)
                return
        self.fields.clear()
        if hasattr(self, 'macro'):
            del self.macro
        for child in self.content.winfo_children():
            child.destroy()
        self.current = key
        self.canvas.yview_moveto(0)
        self.heading.configure(text=dict(PAGES)[key])
        self.description.configure(text='Configurações locais disponíveis. A execução no jogo ainda não está disponível.')
        if key == 'overview':
            self.text('Reconstrução iniciada', GOLD)
            self.text('O novo projeto é independente e tem código-fonte editável.\n'
                      'O aplicativo original permanece na pasta original.')
            self.text('Já disponível: menus, perfis e política de seleção/ataque testada em cenários isolados.\n\n'
                      'Ainda pendente: conexão e leitura do jogo, envio de comandos e as rotinas completas '
                      'de missões, farm, coleta, penas, suprimentos e rodízio.')
        elif key == 'auto_attack':
            self.description.configure(text='Selecionar inimigos próximos e manter o macro contínuo. Sem centro de farm ou posição marcada.')
            self.text('Tecla que liga/desliga o macro contínuo')
            self.macro = tk.StringVar(value=self.profile['macro_key'])
            ttk.Entry(self.content, textvariable=self.macro, width=25).pack(anchor='w', pady=8)
            self.text('A lógica aguarda a confirmação do alvo antes de ligar o macro; desliga antes de trocar '
                      'um alvo inválido e respeita a disponibilidade das habilidades. A integração com o jogo '
                      'é necessária para executar essas ações.')
        elif key == 'diagnostics':
            self.text('Versão de desenvolvimento • código-fonte independente', GOLD)
            self.text('Nenhum executável ou DLL do programa antigo é carregado.\n'
                      'Os testes de política usam observações sintéticas, sem atacar no jogo.\n'
                      'Consulte STATUS.md para o escopo implementado e as pendências.')
        group = 'combat' if key == 'combat' else 'gathering' if key == 'feathers' else key
        for option in self.schema:
            if option['group'] != group:
                continue
            field = option['key']
            value = self.profile['options'].get(field, option.get('default', ''))
            self.text(option.get('label_pt', field))
            kind = option['kind']
            variable = tk.BooleanVar(value=value) if kind == 'bool' else tk.StringVar(value=value)
            widget = (ttk.Checkbutton(self.content, text='Ativar', variable=variable) if kind == 'bool'
                      else ttk.Entry(self.content, textvariable=variable))
            widget.pack(fill='x', pady=(0, 8))
            self.fields[field] = variable, kind
        if key in ('quests', 'gathering', 'feathers', 'inventory', 'accounts'):
            if key in ('quests', 'gathering'):
                self.text('Política e leitores de recursos, missões e inventário testados localmente. '
                          'Movimento nativo integrado; coleta e missões ainda dependem de '
                          'interação contextual, classificação do inventário e catálogo de missões. '
                          'Consulte IMPLEMENTACAO_ROTINAS.md.', GOLD)
            else:
                self.text('Esta rotina ainda precisa ser reconstruída e validada no jogo.', GOLD)


if __name__ == '__main__':
    root = tk.Tk()
    try:
        app = App(root)
        if '--check-ui' in sys.argv:
            root.withdraw()
            for page, _ in PAGES:
                app.show(page)
                root.update_idletasks()
                assert app.current == page
            print(f'Interface: {len(PAGES)} páginas construídas sem iniciar rotinas.')
            root.destroy()
        else:
            root.mainloop()
    except Exception:
        root.destroy()
        raise
