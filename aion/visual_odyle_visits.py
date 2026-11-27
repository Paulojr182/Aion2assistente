"""Local cooldowns for the visual Odyle route."""
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time

REST_SECONDS = 300


class OdyleVisits:
    def __init__(self, path, *, clock=time.time):
        self.path = Path(path)
        self.clock = clock

    def _recent(self, now):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return {}
        if not isinstance(data, list):
            raise ValueError('Registro de pontos de Odyle invalido.')
        return {tuple(row[:-1]): row[-1] for row in data
                if isinstance(row, list) and len(row) in (3, 4)
                and (len(row) == 3 or isinstance(row[2], str))
                and all(type(value) in (int, float) and math.isfinite(value)
                        for value in (row[0], row[1], row[-1]))
                and 0 <= now - row[-1] < REST_SECONDS}

    def resting(self):
        return set(self._recent(self.clock()))

    def defer(self, point):
        now = self.clock()
        recent = self._recent(now)
        recent[tuple(point)] = now
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent, delete=False) as temporary:
            temp_path = Path(temporary.name)
            json.dump([(*coordinates, visited) for coordinates, visited in recent.items()], temporary)
        try:
            os.replace(temp_path, self.path)
        finally:
            temp_path.unlink(missing_ok=True)
