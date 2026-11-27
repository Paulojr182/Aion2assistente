"""Memória dos pontos de recurso (por mapa): vistos no jogo ou importados de uma zona."""
import json
import math
import time
from pathlib import Path


def _flat(a, b):
    return math.dist(a[:2], b[:2])


class NodeMemory:
    def __init__(self, path=None, *, clock=time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        # map_scope -> {key: {'pos': [x,y,z|None], 'name', 'route', 'rest_until', 'seen', 'gathered', 'last'}}
        self.maps = {}
        self._dirty = False
        self._last_save = 0.0
        if self.path and self.path.is_file():
            try:
                data = json.loads(self.path.read_text('utf-8'))
                if isinstance(data, dict):
                    self.maps = {k: v for k, v in data.items() if isinstance(v, dict)}
            except (OSError, ValueError):
                self.maps = {}

    @staticmethod
    def key(name, pos):
        # agrupa a ~2 m na horizontal: o mesmo recurso reaparece com outro ID
        return f'{name}|{round(pos[0] / 200)}|{round(pos[1] / 200)}'

    def _find(self, scope, name, pos):
        """Acha o nó pelo nome e posição (a até ~4 m na horizontal)."""
        nodes = self.maps.get(str(scope), {})
        k = self.key(name, pos)
        if k in nodes:
            return k, nodes[k]
        for other, entry in nodes.items():
            if entry.get('name') == name and _flat(entry['pos'], pos) <= 400:
                return other, entry
        return None, None

    def _new(self, name, pos, route=None):
        return {'pos': [round(pos[0], 1), round(pos[1], 1), None if pos[2] is None else round(pos[2], 1)],
                'name': name, 'route': route, 'rest_until': 0.0, 'seen': None, 'gathered': 0, 'last': None}

    def remember(self, scope, name, pos):
        """Recurso visto no jogo: grava ou completa a altura de um ponto importado."""
        if not scope or not pos:
            return
        nodes = self.maps.setdefault(str(scope), {})
        k, entry = self._find(scope, name, pos)
        if entry is None:
            entry = nodes[self.key(name, pos)] = self._new(name, pos)
        entry['seen'] = self.clock()
        if entry['pos'][2] is None and len(pos) > 2 and pos[2] is not None:
            entry['pos'][2] = round(pos[2], 1)
        self._dirty = True

    def add_route_node(self, scope, name, pos, *, route):
        nodes = self.maps.setdefault(str(scope), {})
        k, entry = self._find(scope, name, pos)
        if entry is not None:
            entry['route'] = route
            self._dirty = True
            return False
        nodes[self.key(name, pos)] = self._new(name, pos, route)
        self._dirty = True
        return True

    def rest(self, scope, name, pos, seconds, *, gathered=False):
        if not scope or not pos:
            return
        nodes = self.maps.setdefault(str(scope), {})
        k, entry = self._find(scope, name, pos)
        if entry is None:
            entry = nodes[self.key(name, pos)] = self._new(name, pos)
        entry['rest_until'] = self.clock() + seconds
        if gathered:
            entry['gathered'] = entry.get('gathered', 0) + 1
            entry['last'] = self.clock()
        self._dirty = True

    def nearest_ready(self, scope, here, *, names=None, route=None, anchor=None, radius=None, exclude=()):
        best = None
        now = self.clock()
        for k, entry in self.maps.get(str(scope), {}).items():
            if k in exclude or entry.get('rest_until', 0) > now:
                continue
            if route:
                if entry.get('route') != route:
                    continue
            elif names and entry.get('name') not in names:
                continue
            pos = entry.get('pos')
            if not pos or len(pos) != 3:
                continue
            if radius and anchor is not None and _flat(pos, anchor) > radius:
                continue
            d = _flat(pos, here) if pos[2] is None else math.dist(pos, here)
            if best is None or d < best[0]:
                best = (d, k, entry)
        return best

    def routes(self, scope=None):
        found = {}
        for sc, nodes in self.maps.items():
            if scope and sc != str(scope):
                continue
            for entry in nodes.values():
                if entry.get('route'):
                    found[(sc, entry['route'])] = found.get((sc, entry['route']), 0) + 1
        return found

    def route_nodes(self, scope, route):
        return [(k, e) for k, e in self.maps.get(str(scope), {}).items() if e.get('route') == route]

    def remove_route(self, scope, route):
        nodes = self.maps.get(str(scope), {})
        for k in [k for k, e in nodes.items() if e.get('route') == route]:
            del nodes[k]
        self._dirty = True

    def count(self, scope):
        return len(self.maps.get(str(scope), {}))

    def save(self, force=False):
        if not self.path or not self._dirty:
            return
        if not force and self.clock() - self._last_save < 10:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(self.maps, ensure_ascii=False), 'utf-8')
            tmp.replace(self.path)
            self._dirty = False
            self._last_save = self.clock()
        except OSError:
            pass
