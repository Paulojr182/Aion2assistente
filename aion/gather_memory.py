"""Memória dos pontos de recurso já vistos (por mapa), para voltar quando renascem."""
import json
import math
import time
from pathlib import Path


class NodeMemory:
    def __init__(self, path=None, *, clock=time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self.maps = {}           # map_scope -> {key: {'pos': [x,y,z], 'name': str, 'rest_until': float, 'seen': float}}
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
        # agrupa nós a ~2 m para o mesmo recurso que reaparece com outro ID
        return f'{name}|{round(pos[0] / 200)}|{round(pos[1] / 200)}|{round(pos[2] / 200)}'

    def remember(self, scope, name, pos):
        if not scope or not pos:
            return
        nodes = self.maps.setdefault(str(scope), {})
        k = self.key(name, pos)
        entry = nodes.get(k)
        if entry is None:
            nodes[k] = {'pos': [round(v, 1) for v in pos], 'name': name, 'rest_until': 0.0, 'seen': self.clock()}
        else:
            entry['seen'] = self.clock()
        self._dirty = True

    def rest(self, scope, name, pos, seconds):
        if not scope or not pos:
            return
        nodes = self.maps.setdefault(str(scope), {})
        k = self.key(name, pos)
        entry = nodes.setdefault(k, {'pos': [round(v, 1) for v in pos], 'name': name, 'rest_until': 0.0,
                                     'seen': self.clock()})
        entry['rest_until'] = self.clock() + seconds
        self._dirty = True

    def nearest_ready(self, scope, here, *, names=None, anchor=None, radius=None, exclude=()):
        best = None
        now = self.clock()
        for k, entry in self.maps.get(str(scope), {}).items():
            if k in exclude or entry.get('rest_until', 0) > now:
                continue
            if names and entry.get('name') not in names:
                continue
            pos = entry.get('pos')
            if not pos or len(pos) != 3:
                continue
            if radius and anchor is not None and math.dist(pos[:2], anchor[:2]) > radius:
                continue
            d = math.dist(pos, here)
            if best is None or d < best[0]:
                best = (d, k, entry)
        return best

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
