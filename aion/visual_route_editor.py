"""Desktop editor for visual gathering routes."""
import sqlite3
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from .visual_route_catalog import RoutePolicy, point_key

FLIGHTS = {'auto': 'Quando necessário', 'ground': 'Somente por terra', 'always': 'Sempre'}
SETTINGS = {
    'radius': 'Raio a partir do início (m)',
    'cooldown': 'Descanso do ponto (s)',
    'retry': 'Nova tentativa do ponto (s)',
    'disable_after': 'Desativar ponto após falhas',
    'failure_limit': 'Descansar após falhas na rota',
    'failure_wait': 'Duração do descanso por falhas (s)',
    'watchdog': 'Pausar sem coleta após (s)',
    'break_interval': 'Intervalo de pausas (s)',
    'break_duration': 'Duração da pausa (s)',
    'travel_timeout': 'Tempo máximo de trajeto (s)',
    'remark_interval': 'Intervalo para remarcar (s)',
    'climb_seconds': 'Prazo de subida (s, 0 = automático)',
}


class RouteEditor(tk.Toplevel):
    def __init__(self, parent, catalog, route, changed, capture):
        super().__init__(parent)
        self.title('Rotas de coleta')
        self.geometry('760x575')
        self.minsize(650, 460)
        self.transient(parent)
        self.grab_set()
        self.catalog, self.route, self.changed, self.capture = catalog, route, changed, capture
        top = ttk.Frame(self, padding=10)
        top.pack(fill='x')
        self.choice = ttk.Combobox(top, state='readonly')
        self.choice.pack(side='left', fill='x', expand=True)
        self.choice.bind('<<ComboboxSelected>>', self.choose)
        for title, action in (('Nova', self.create_route), ('Importar', self.import_route),
                              ('Exportar', self.export_route), ('Mapa', self.bind_profile), ('Configurar', self.settings)):
            ttk.Button(top, text=title, command=lambda action=action: self.call(action)).pack(side='left')
        tabs = ttk.Notebook(self)
        tabs.pack(fill='both', expand=True, padx=10, pady=(0, 10))
        listing = ttk.Frame(tabs)
        tabs.add(listing, text='Pontos')
        self.table = ttk.Treeview(listing, columns=('name', 'coordinates', 'state', 'count'), show='headings')
        for column, title, width in (('name', 'Recurso', 150), ('coordinates', 'Coordenadas', 170),
                                     ('state', 'Estado', 100), ('count', 'Coletas / Falhas', 90)):
            self.table.heading(column, text=title)
            self.table.column(column, width=width)
        scrollbar = ttk.Scrollbar(listing, command=self.table.yview)
        self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right', fill='y')
        self.table.pack(fill='both', expand=True)
        row = ttk.Frame(listing)
        row.pack(fill='x')
        for title, action in (('Adicionar ponto', self.add), ('Registrar próximos', self.record),
                              ('Reativar', self.reactivate), ('Remover', self.remove_point)):
            ttk.Button(row, text=title, command=lambda action=action: self.call(action)).pack(side='left')
        self.map_image = None
        self.map = tk.Canvas(tabs, bg='#0b1119', highlightthickness=0)
        tabs.add(self.map, text='Mapa da rota')
        self.map.bind('<Configure>', self.draw_map)
        self.events = tk.Listbox(tabs, bg='#0b1119', fg='#e4edf7')
        tabs.add(self.events, text='Atividade recente')
        self.refresh()

    def call(self, action):
        try:
            action()
        except (ValueError, OSError, sqlite3.Error) as exc:
            messagebox.showerror('Rotas de coleta', str(exc), parent=self)

    def require_route(self):
        if self.route is None:
            raise ValueError('Crie ou selecione uma rota primeiro.')
        return self.route

    def refresh(self):
        self.routes = self.catalog.routes()
        self.choice['values'] = ['Recursos ao vivo'] + [f'{region} / {name}' for _, region, name in self.routes]
        self.choice.current(next((i for i, row in enumerate(self.routes, 1) if row[0] == self.route), 0))
        self.points = self.catalog.points(self.route) if self.route is not None else []
        self.profile = self.catalog.map_profile(self.catalog.region(self.route)) if self.route is not None else None
        self.table.delete(*self.table.get_children())
        now = time.time()
        for i, point in enumerate(self.points):
            remaining = max(0, int(point.cooldown_until - now))
            state = 'Desativado' if point.disabled else f'{point.result} · {remaining}s' if remaining else 'Pronto'
            if point.aerial:
                state += ' · ar'
            self.table.insert('', 'end', iid=str(i), values=(point.name,
                              ', '.join(f'{value:.0f}' for value in point.key[1:]),
                              state, f'{point.collected} / {point.failures}'))
        self.events.delete(0, 'end')
        for at, phase, detail in self.catalog.recent_events():
            self.events.insert('end', f'{time.strftime("%H:%M:%S", time.localtime(at))}  {phase}  {detail}')
        self.draw_map()
        self.changed(self.route)

    def draw_map(self, _event=None):
        self.map.delete('all')
        if not self.points:
            self.map.create_text(20, 20, text='Adicione pontos para visualizar o percurso.', anchor='nw', fill='#a7bdd3')
            return
        x0, x1 = min(p.x for p in self.points), max(p.x for p in self.points)
        y0, y1 = min(p.y for p in self.points), max(p.y for p in self.points)
        w, h = max(1, self.map.winfo_width() - 80), max(1, self.map.winfo_height() - 80)
        scale = min(w / max(1, x1 - x0), h / max(1, y1 - y0))
        positions = [(40 + (p.x - x0) * scale, 40 + (y1 - p.y) * scale) for p in self.points]
        if self.profile:
            import json
            from PIL import Image, ImageTk
            from .map_calibration import MapCalibration

            try:
                config = json.loads(self.profile.read_text(encoding='utf-8-sig'))
                with Image.open(self.profile.with_suffix('.png')) as reference:
                    calibration = MapCalibration.fit(reference.size, config['landmarks'], config['click_bounds'])
                    preview = reference.copy()
                    preview.thumbnail((int(w + 40), int(h + 40)))
                    x_scale = preview.width / reference.width
                    y_scale = preview.height / reference.height
                projected = [calibration.project(point.key[1:]) for point in self.points]
                positions = [(20 + x * x_scale, 20 + y * y_scale) for x, y in projected]
                self.map_image = ImageTk.PhotoImage(preview, master=self.map)
                self.map.create_image(20, 20, image=self.map_image, anchor='nw')
            except (OSError, TypeError, ValueError, KeyError):
                self.map_image = None
        if len(positions) > 1:
            self.map.create_line(*(axis for point in positions for axis in point), fill='#57728d', dash=(4, 4))
        now = time.time()
        for i, (point, (x, y)) in enumerate(zip(self.points, positions), 1):
            color = '#8c9aa7' if point.disabled else '#e8be71' if point.cooldown_until > now else '#77e5ca'
            self.map.create_oval(x-5, y-5, x+5, y+5, fill=color, outline='')
            self.map.create_text(x+9, y-8, text=f'{i}. {point.name}', fill='#e4edf7', anchor='w')

    def choose(self, _event):
        index = self.choice.current()
        self.route = self.routes[index - 1][0] if index > 0 else None
        self.refresh()

    def create_route(self):
        region = simpledialog.askstring('Nova rota', 'Região', initialvalue='Verteron', parent=self)
        if region is None:
            return
        name = simpledialog.askstring('Nova rota', 'Nome da rota', parent=self)
        if name is not None:
            self.route = self.catalog.create(region, name)
            self.refresh()

    def import_route(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[('Rota JSON', '*.json')])
        if path:
            self.route = self.catalog.import_file(path)
            self.refresh()

    def export_route(self):
        route = self.require_route()
        path = filedialog.asksaveasfilename(parent=self, defaultextension='.json', filetypes=[('Rota JSON', '*.json')])
        if path:
            self.catalog.export_file(route, path)

    def bind_profile(self):
        region = self.catalog.region(self.require_route())
        path = filedialog.askopenfilename(parent=self, filetypes=[('Calibração de mapa JSON', '*.json')])
        if path:
            self.catalog.bind_profile(region, path)
            self.refresh()

    def add(self):
        route = self.require_route()
        name = simpledialog.askstring('Adicionar ponto', 'Nome do recurso', parent=self)
        if name is None:
            return
        coords = simpledialog.askstring('Adicionar ponto', 'X, Y, Z em coordenadas do jogo', parent=self)
        if coords is not None:
            key = point_key(name, tuple(float(v.strip()) for v in coords.split(',')))
            aerial = name.strip() == 'Od' or messagebox.askyesno('Adicionar ponto', 'O ponto exige voo?', parent=self)
            self.catalog.add(route, key[0], key[1:], aerial=aerial)
            self.refresh()

    def record(self):
        route = self.require_route()
        self.destroy()
        self.capture(route)

    def reactivate(self):
        self.edit_selected(remove=False)

    def remove_point(self):
        self.edit_selected(remove=True)

    def edit_selected(self, *, remove):
        route = self.require_route()
        for row in self.table.selection():
            self.catalog.edit_point(route, self.points[int(row)].key, remove=remove)
        self.refresh()

    def settings(self):
        route = self.require_route()
        policy = self.catalog.policy(route)
        dialog = tk.Toplevel(self)
        dialog.title('Configurações da rota')
        dialog.transient(self)
        dialog.grab_set()

        def restore_grab(event):
            if event.widget == dialog and self.winfo_exists():
                self.grab_set()

        dialog.bind('<Destroy>', restore_grab)
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill='both', expand=True)
        name = tk.StringVar(dialog, value=next(name for rid, _, name in self.routes if rid == route))
        flight = tk.StringVar(dialog, value=FLIGHTS[policy.flight])
        values = {}
        for i, (key, title) in enumerate([('name', 'Nome'), ('flight', 'Voo'), *SETTINGS.items()]):
            ttk.Label(frame, text=title).grid(row=i, column=0, sticky='w', pady=2)
            if key == 'flight':
                field = ttk.Combobox(frame, textvariable=flight, state='readonly', values=list(FLIGHTS.values()))
            else:
                var = name if key == 'name' else tk.StringVar(dialog, str(getattr(policy, key)))
                if key != 'name':
                    values[key] = var
                field = ttk.Entry(frame, textvariable=var)
            field.grid(row=i, column=1, sticky='ew', padx=(10, 0))
        ttk.Label(frame, text='0 desativa raio, limite de falhas, pausas, vigia ou remarcação.').grid(
            row=i+1, column=0, columnspan=2, sticky='w', pady=6)
        explore = tk.BooleanVar(dialog, policy.explore)
        record = tk.BooleanVar(dialog, policy.auto_record)
        ttk.Checkbutton(frame, text='Explorar pontos ativos fora da rota', variable=explore).grid(row=i+2, sticky='w')
        ttk.Checkbutton(frame, text='Gravar novos pontos coletados', variable=record).grid(row=i+3, sticky='w')
        minimap = tk.BooleanVar(dialog, policy.minimap_confirm)
        captures = tk.BooleanVar(dialog, policy.capture_failures)
        ttk.Checkbutton(frame, text='Confirmar Od pelo perfil do minimapa', variable=minimap).grid(row=i+4, sticky='w')
        ttk.Checkbutton(frame, text='Guardar imagens locais de falhas', variable=captures).grid(row=i+5, sticky='w')

        def save():
            options = {key: int(var.get()) for key, var in values.items()}
            options.update(flight=next(key for key, value in FLIGHTS.items() if value == flight.get()),
                           explore=explore.get(), auto_record=record.get(),
                           minimap_confirm=minimap.get(), capture_failures=captures.get(), reenter_inactive=reentry.get())
            self.catalog.configure(route, name.get(), RoutePolicy(**options))
            dialog.destroy()
            self.refresh()

        reentry = tk.BooleanVar(dialog, policy.reenter_inactive)
        ttk.Checkbutton(frame, text='Reentrar após aviso de inatividade', variable=reentry).grid(
            row=i+6, sticky='w')

        ttk.Button(frame, text='Salvar', command=lambda: self.call(save)).grid(row=i+7, column=1, sticky='e')
