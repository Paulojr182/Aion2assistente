"""Local storage for ground approaches verified by a successful gather."""
from contextlib import closing
import json
import math
from pathlib import Path
import sqlite3

SCHEMA = '''CREATE TABLE IF NOT EXISTS ground_approach (
    map TEXT, source INTEGER, x REAL, y REAL, z REAL,
    ax REAL, ay REAL, az REAL, PRIMARY KEY (map, source, x, y, z)
)'''
CATALOG_SCHEMA = '''CREATE TABLE IF NOT EXISTS map_marker (
    definition INTEGER, x REAL, y REAL, PRIMARY KEY (definition, x, y)
)'''


class GatherNodes:
    def __init__(self, path):
        self.path = Path(path)

    def load(self, key):
        if not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute(
                'SELECT ax, ay, az FROM ground_approach WHERE map = ? AND source = ? AND x = ? AND y = ? AND z = ?',
                key,
            ).fetchone()

    def confirmed_routes(self):
        routes = {}
        if self.path.is_file():
            with closing(sqlite3.connect(self.path)) as db:
                for scope, x, y, z in db.execute(
                    'SELECT DISTINCT map, ax, ay, az FROM ground_approach ORDER BY map, ax, ay, az'
                ):
                    routes.setdefault(scope, []).append((x, y, z))
        return routes

    def confirmed_locations(self, map_scope):
        if not self.path.is_file():
            return {}
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                'SELECT source, x, y, z, ax, ay, az FROM ground_approach WHERE map = ?', (map_scope,),
            )
            return {tuple(row[:4]): tuple(row[4:]) for row in rows}

    def save(self, key, point):
        if point is None and not self.path.exists():
            return
        if point is not None and (not all(math.isfinite(axis) for axis in point)
                                  or math.dist(key[2:], point) > 450.0):
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(SCHEMA)
            if point is None:
                db.execute('DELETE FROM ground_approach WHERE map = ? AND source = ? AND x = ? AND y = ? AND z = ?', key)
            else:
                db.execute('REPLACE INTO ground_approach VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (*key, *point))

    def export_file(self, path):
        path = Path(path)
        if path.resolve() == self.path.resolve():
            raise ValueError('Escolha outro arquivo para exportar os nós.')
        rows = []
        if self.path.is_file():
            with closing(sqlite3.connect(self.path)) as db:
                rows = db.execute('SELECT * FROM ground_approach ORDER BY map, source, x, y, z').fetchall()
        markers = sorted(self.markers())
        path.write_text(json.dumps({'format': 'aion-gather-nodes', 'version': 1, 'nodes': rows,
                                    'markers': markers},
                                   ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
        return len(rows) + len(markers)

    def import_file(self, path):
        path = Path(path)
        if path.stat().st_size > 32_000_000:
            raise ValueError('Arquivo de nós maior que 32 MB.')
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        if isinstance(data, dict) and isinstance(data.get('result'), dict):
            return self.import_markers(data['result'].get('data'))
        if (not isinstance(data, dict) or data.get('format') != 'aion-gather-nodes'
                or data.get('version') != 1 or not isinstance(data.get('nodes'), list)):
            raise ValueError('Formato de nós de coleta desconhecido.')
        rows = data['nodes']
        for row in rows:
            if (not isinstance(row, list) or len(row) != 8
                    or not isinstance(row[0], str) or not row[0].startswith('/Game/')
                    or type(row[1]) is not int or not 0 < row[1] <= 0xffffffff
                    or any(type(axis) not in (int, float) or not -1e7 <= axis <= 1e7 for axis in row[2:])
                    or math.dist(row[2:5], row[5:]) > 450.0):
                raise ValueError('O arquivo contém um nó inválido.')
        markers = data.get('markers', [])
        if not isinstance(markers, list) or any(
            not isinstance(marker, list) or len(marker) != 3
            or type(marker[0]) is not int or not 0 < marker[0] <= 0xffffffff
            or any(type(axis) not in (int, float) or not -1e7 <= axis <= 1e7 for axis in marker[1:])
            for marker in markers
        ):
            raise ValueError('O arquivo contém um marcador inválido.')
        if not rows and not markers:
            return 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(SCHEMA)
            db.execute(CATALOG_SCHEMA)
            approaches = db.executemany(
                'INSERT OR IGNORE INTO ground_approach VALUES (?, ?, ?, ?, ?, ?, ?, ?)', rows,
            ).rowcount
            catalog = db.executemany(
                'INSERT OR IGNORE INTO map_marker VALUES (?, ?, ?)', markers,
            ).rowcount
            return approaches + catalog

    def import_markers(self, entries):
        if not isinstance(entries, list):
            raise ValueError('Catálogo de marcadores inválido.')
        rows = set()
        for entry in entries:
            if not isinstance(entry, dict) or entry.get('mapType') != 'gatherable':
                continue
            marker = str(entry.get('id', '')).split('-', 2)
            if (len(marker) != 3 or marker[0] != 'gatherable' or len(marker[1]) > 10
                    or not marker[1].isascii() or not marker[1].isdigit()):
                continue
            definition = int(marker[1])
            if not 0 < definition <= 0xffffffff:
                continue
            coordinates = entry.get('coordinates')
            if not isinstance(coordinates, list):
                continue
            for point in coordinates:
                if (isinstance(point, list) and len(point) >= 2
                        and all(type(axis) in (int, float) and -1e7 <= axis <= 1e7 for axis in point[:2])):
                    # The catalog uses map Y, which has the opposite sign from world Y.
                    rows.add((definition, round(point[0], 1), round(-point[1], 1)))
        if not rows:
            raise ValueError('O catálogo não contém marcadores de coleta utilizáveis.')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(SCHEMA)
            db.execute(CATALOG_SCHEMA)
            return db.executemany('INSERT OR IGNORE INTO map_marker VALUES (?, ?, ?)', rows).rowcount

    def markers(self):
        if not self.path.is_file():
            return set()
        with closing(sqlite3.connect(self.path)) as db:
            table = db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'map_marker'")
            if table.fetchone() is None:
                return set()
            return set(db.execute('SELECT definition, x, y FROM map_marker'))
