"""Persistent routes and per-point collection history on the calibrated game map."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sqlite3
import threading
import time


@dataclass(frozen=True)
class RoutePolicy:
    radius: int = 0
    flight: str = 'auto'
    explore: bool = False
    auto_record: bool = True
    minimap_confirm: bool = False
    capture_failures: bool = False
    reenter_inactive: bool = False
    cooldown: int = 300
    retry: int = 25
    disable_after: int = 3
    failure_limit: int = 10
    failure_wait: int = 300
    watchdog: int = 900
    break_interval: int = 0
    break_duration: int = 600
    travel_timeout: int = 60
    remark_interval: int = 10
    climb_seconds: int = 0

    def __post_init__(self):
        for key, value in vars(self).items():
            if key in ('explore', 'auto_record', 'minimap_confirm', 'capture_failures', 'reenter_inactive'):
                valid = type(value) is bool
            elif key == 'flight':
                valid = value in ('auto', 'ground', 'always')
            else:
                minimum = 1 if key in ('cooldown', 'retry', 'travel_timeout', 'break_duration', 'failure_wait') else 0
                valid = type(value) is int and minimum <= value <= 86400
            if not valid:
                raise ValueError(f'Configuração de rota inválida ({key}).')


@dataclass(frozen=True)
class RoutePoint:
    name: str
    x: float
    y: float
    z: float
    aerial: bool
    cooldown_until: float
    collected: int
    failures: int
    result: str
    disabled: bool

    @property
    def key(self):
        return self.name, self.x, self.y, self.z


def label(value):
    if isinstance(value, str) and 0 < len(value.strip()) <= 100 and value.strip().isprintable():
        return value.strip()
    raise ValueError('Informe um nome válido de até 100 caracteres.')


def point_key(name, position):
    if not isinstance(position, (list, tuple)) or len(position) != 3 or any(
            type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e9 for value in position):
        raise ValueError('O ponto precisa de três coordenadas válidas.')
    return label(name), *(round(value, 2) for value in position)


SCHEMA = '''
CREATE TABLE IF NOT EXISTS visual_region (
    name TEXT PRIMARY KEY COLLATE NOCASE, profile TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS visual_route (
    id INTEGER PRIMARY KEY, region TEXT NOT NULL, name TEXT NOT NULL,
    policy TEXT NOT NULL, UNIQUE(region,name)
);
CREATE TABLE IF NOT EXISTS visual_point (
    id INTEGER PRIMARY KEY, region TEXT NOT NULL, name TEXT NOT NULL,
    x REAL NOT NULL, y REAL NOT NULL, z REAL NOT NULL, aerial INTEGER NOT NULL,
    cooldown_until REAL NOT NULL DEFAULT 0, collected INTEGER NOT NULL DEFAULT 0,
    result TEXT NOT NULL DEFAULT '', UNIQUE(region,name,x,y,z)
);
CREATE TABLE IF NOT EXISTS visual_route_member (
    route INTEGER NOT NULL REFERENCES visual_route(id) ON DELETE CASCADE,
    point INTEGER NOT NULL REFERENCES visual_point(id), ordering INTEGER NOT NULL,
    failures INTEGER NOT NULL DEFAULT 0, disabled INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(route,point)
);
CREATE TABLE IF NOT EXISTS visual_route_event (
    id INTEGER PRIMARY KEY, at REAL NOT NULL, route INTEGER REFERENCES visual_route(id) ON DELETE SET NULL,
    phase TEXT NOT NULL, detail TEXT NOT NULL
);
'''


class RouteCatalog:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('PRAGMA foreign_keys = ON')
            yield db

    def routes(self):
        with self.connect() as db:
            return db.execute('SELECT id,region,name FROM visual_route ORDER BY region,name').fetchall()

    def create(self, region, name, policy=RoutePolicy()):
        with self.connect() as db:
            return self._save_route(db, region, name, policy)

    @staticmethod
    def _save_route(db, region, name, policy):
        cursor = db.execute(
            'INSERT INTO visual_route(region,name,policy) VALUES (?,?,?) RETURNING id',
            (label(region), label(name), json.dumps(vars(policy))),
        )
        return cursor.fetchone()[0]

    def region(self, route):
        with self.connect() as db:
            row = db.execute('SELECT region FROM visual_route WHERE id=?', (route,)).fetchone()
        if row is None:
            raise ValueError('Selecione uma rota existente.')
        return row[0]

    def map_profile(self, region):
        with self.connect() as db:
            row = db.execute('SELECT profile FROM visual_region WHERE name=?', (region,)).fetchone()
        return Path(row[0]) if row else None

    def bind_profile(self, region, path):
        from PIL import Image
        from .map_calibration import MapCalibration

        path = Path(path).resolve()
        profile = json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(profile, dict) or str(profile.get('map', '')).casefold() != region.casefold():
            raise ValueError('O mapa selecionado pertence a outra região.')
        try:
            with Image.open(path.with_suffix('.png')) as image:
                MapCalibration.fit(image.size, profile['landmarks'], profile['click_bounds'])
        except KeyError as exc:
            raise ValueError('A referência está sem os dados de calibração.') from exc
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO visual_region(name,profile) VALUES (?,?)', (region, str(path)))

    def configure(self, route, name, policy):
        with self.connect() as db:
            db.execute('UPDATE visual_route SET name=?,policy=? WHERE id=?',
                       (label(name), json.dumps(vars(policy)), route))

    def policy(self, route):
        with self.connect() as db:
            row = db.execute('SELECT policy FROM visual_route WHERE id=?', (route,)).fetchone()
        if row is None:
            raise ValueError('Selecione uma rota existente.')
        return RoutePolicy(**json.loads(row[0]))

    def points(self, route):
        with self.connect() as db:
            return [RoutePoint(*row) for row in db.execute('''
                SELECT p.name,p.x,p.y,p.z,p.aerial,p.cooldown_until,p.collected,m.failures,p.result,m.disabled
                FROM visual_route_member m JOIN visual_point p ON p.id=m.point
                WHERE m.route=? ORDER BY m.ordering
            ''', (route,))]

    @staticmethod
    def _member(db, route, key, aerial):
        row = db.execute('SELECT region FROM visual_route WHERE id=?', (route,)).fetchone()
        if row is None:
            raise ValueError('Selecione uma rota existente.')
        point = db.execute('''
            INSERT INTO visual_point(region,name,x,y,z,aerial) VALUES (?,?,?,?,?,?)
            ON CONFLICT(region,name,x,y,z) DO UPDATE SET aerial=max(aerial,excluded.aerial)
            RETURNING id
        ''', (*row, *key, bool(aerial))).fetchone()[0]
        db.execute('''
            INSERT OR IGNORE INTO visual_route_member(route,point,ordering)
            SELECT ?,?,coalesce(max(ordering),0)+1 FROM visual_route_member WHERE route=?
        ''', (route, point, route))
        return point

    def add(self, route, name, position, *, aerial=False):
        with self.connect() as db:
            self._member(db, route, point_key(name, position), aerial)

    def add_nodes(self, route, nodes):
        with self.connect() as db:
            existing = db.execute('SELECT count(*) FROM visual_route_member WHERE route=?', (route,)).fetchone()[0]
            for node in nodes:
                self._member(db, route, point_key(node.name, node.position),
                             node.name == 'Od' or node.rise > max(300, node.reach))
            added = db.execute('SELECT count(*) FROM visual_route_member WHERE route=?', (route,)).fetchone()[0]
        return added - existing

    def edit_point(self, route, key, *, remove=False):
        with self.connect() as db:
            point = '''SELECT p.id FROM visual_point p JOIN visual_route r ON r.region=p.region
                       WHERE r.id=? AND (p.name,p.x,p.y,p.z)=(?,?,?,?)'''
            action = 'DELETE FROM visual_route_member' if remove else (
                'UPDATE visual_route_member SET failures=0,disabled=0')
            db.execute(f'{action} WHERE route=? AND point=({point})', (route, route, *key))

    def result(self, route, node, outcome, policy, *, known=False, aerial=False, now=None):
        if outcome not in ('coletado', 'vazio', 'falha', 'incerto'):
            raise ValueError('Resultado de coleta desconhecido.')
        if not known and (outcome != 'coletado' or not policy.auto_record):
            return
        now = time.time() if now is None else now
        key = point_key(node.name, node.position)
        with self.connect() as db:
            point = self._member(db, route, key, aerial or node.name == 'Od')
            success = outcome == 'coletado'
            timeout = policy.cooldown if success else policy.retry
            db.execute('''
                UPDATE visual_point SET cooldown_until=?,collected=collected+?,result=? WHERE id=?
            ''', (now + timeout, int(success), outcome, point))
            if success:
                db.execute('UPDATE visual_route_member SET failures=0 WHERE route=? AND point=?', (route, point))
            elif outcome in ('falha', 'incerto'):
                db.execute('''
                    UPDATE visual_route_member SET failures=failures+1,
                    disabled=CASE WHEN ?>0 AND failures+1>=? THEN 1 ELSE disabled END
                    WHERE route=? AND point=?
                ''', (policy.disable_after, policy.disable_after, route, point))

    def event(self, route, phase, detail):
        with self.connect() as db:
            db.execute('INSERT INTO visual_route_event(at,route,phase,detail) VALUES (?,?,?,?)',
                       (time.time(), route, phase, str(detail)[:500]))
            db.execute('DELETE FROM visual_route_event WHERE id < (SELECT max(id)-1999 FROM visual_route_event)')

    def export_file(self, route, path):
        row = next((row for row in self.routes() if row[0] == route), None)
        if row is None:
            raise ValueError('Selecione uma rota existente.')
        _, region, name = row
        payload = {
            'format': 'aion-visual-route', 'version': 1, 'region': region, 'name': name,
            'policy': {**vars(self.policy(route)), 'capture_failures': False},
            'points': [{'name': point.name, 'position': point.key[1:], 'aerial': bool(point.aerial)}
                       for point in self.points(route)],
        }
        path = Path(path)
        if path.resolve() == self.path.resolve():
            raise ValueError('Escolha um arquivo JSON diferente do banco de rotas.')
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')

    def import_file(self, path):
        path = Path(path)
        if path.stat().st_size > 8_000_000:
            raise ValueError('Arquivo de rota excede 8 MB.')
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        if (not isinstance(data, dict) or data.get('format') != 'aion-visual-route' or data.get('version') != 1
                or not isinstance(data.get('policy'), dict) or not isinstance(data.get('points'), list)):
            raise ValueError('Arquivo de rota visual inválido.')
        try:
            policy = RoutePolicy(**{**data['policy'], 'capture_failures': False})
            points = [(point_key(item['name'], item['position']), item['aerial']) for item in data['points']]
        except (TypeError, KeyError) as exc:
            raise ValueError('Ponto ou configuração inválida no arquivo.') from exc
        if any(type(aerial) is not bool for _, aerial in points):
            raise ValueError('Modo de voo inválido no arquivo.')
        with self.connect() as db:
            region, name = label(data.get('region')), label(data.get('name'))
            row = db.execute('SELECT id FROM visual_route WHERE region=? AND name=?', (region, name)).fetchone()
            route = row[0] if row else self._save_route(db, region, name, policy)
            for key, aerial in points:
                self._member(db, route, key, aerial)
        return route

    def recent_events(self, limit=40):
        with self.connect() as db:
            return db.execute('SELECT at,phase,detail FROM visual_route_event ORDER BY id DESC LIMIT ?',
                              (limit,)).fetchall()


class RouteSession:
    def __init__(self, catalog, route, policy=None, *, clock=time.monotonic, wall=time.time):
        self.catalog = catalog
        self.route = route
        self.policy = policy or (catalog.policy(route) if route is not None else RoutePolicy())
        self.clock, self.wall = clock, wall
        self.pause = threading.Event()
        self.pause_reason = None
        self.focus_lost = False
        self.defeated = False
        self.aerial_spots = set()
        self.retry_after = {}
        self.resume_target = None
        self.origin = None
        self.cursor = None
        self.last_progress = clock()
        self.break_at = self.last_progress + self.policy.break_interval
        self.wait_until = 0
        self.failures = 0
        self.members = {}
        self.available_count = 0
        self.last_log = None

    def candidates(self, nodes, location=None):
        self.members = {member.key: member for member in self.catalog.points(self.route)} if self.route is not None else {}
        if self.origin is None and location is not None:
            self.origin = tuple(location[:2])
        if self.policy.radius and self.origin is None:
            self.available_count = 0
            return []
        active = {}
        for node in nodes:
            key = point_key(node.name, node.position)
            member = self.members.get(key)
            if self.policy.radius and math.dist(self.origin, node.point) > self.policy.radius * 100:
                continue
            needs_flight = node.name == 'Od' or (member is not None and member.aerial)
            if self.policy.flight == 'ground' and needs_flight:
                continue
            if member and (member.disabled or member.cooldown_until > self.wall()):
                continue
            active[key] = node
        keys = list(self.members)
        if keys and self.cursor in keys:
            index = keys.index(self.cursor) + 1
            keys = keys[index:] + keys[:index]
        ordered = [active[key] for key in keys if key in active]
        if self.route is None or self.policy.explore or not keys:
            ordered.extend(node for key, node in active.items() if key not in self.members)
        if self.resume_target in active:
            node = active[self.resume_target]
            if node in ordered:
                ordered.remove(node)
                ordered.insert(0, node)
        self.available_count = len(ordered)
        return ordered

    def progress(self):
        now = self.wall()
        return {
            'available': self.available_count,
            'cooldown': sum(not point.disabled and point.cooldown_until > now for point in self.members.values()),
            'disabled': sum(point.disabled for point in self.members.values()),
            'target': self.resume_target[0] if self.resume_target is not None else None,
        }

    def needs_flight(self, node):
        member = self.members.get(point_key(node.name, node.position))
        return (self.policy.flight == 'always' or node.name == 'Od'
                or (member is not None and member.aerial))

    def begin(self, node):
        self.resume_target = point_key(node.name, node.position)

    def finish(self, node, outcome, *, aerial=False):
        key = point_key(node.name, node.position)
        if key in self.members or outcome == 'coletado':
            self.cursor = key
        self.resume_target = None
        self.available_count = max(0, self.available_count - 1)
        wait = self.policy.cooldown if outcome == 'coletado' else self.policy.retry
        self.retry_after[node.visit_key] = self.clock() + wait
        if self.route is not None:
            self.catalog.result(self.route, node, outcome, self.policy, known=key in self.members,
                                aerial=aerial, now=self.wall())
            self.members = {point.key: point for point in self.catalog.points(self.route)}
        self.log(outcome, node.name)
        if outcome == 'coletado':
            self.last_progress = self.clock()
            self.failures = 0
        elif outcome in ('falha', 'incerto'):
            self.failures += 1
            if self.policy.failure_limit and self.failures >= self.policy.failure_limit:
                self.wait_until = self.clock() + self.policy.failure_wait
                self.failures = 0

    def capture_failure(self, image):
        if not self.policy.capture_failures:
            return
        import uuid

        directory = self.catalog.path.parent / 'visual_route_diagnostics'
        directory.mkdir(exist_ok=True)
        path = directory / f'{time.time_ns()}-{uuid.uuid4().hex}.png'
        result = image.copy()
        result.thumbnail((1280, 720))
        result.save(path)
        for expired in sorted(directory.glob('*.png'), reverse=True)[24:]:
            expired.unlink(missing_ok=True)

    def log(self, phase, detail):
        if self.last_log != (phase, detail):
            self.last_log = phase, detail
            self.catalog.event(self.route, phase, detail)
