"""Catálogo público de recursos por zona (dados do mapa questlog).

Lê o markers.json do cache local (o mesmo arquivo público que o Gatherion baixa)
ou uma cópia em data/questlog/. Coordenadas do catálogo viram coordenadas do
jogo como (x, -y); a altura não vem no catálogo e é lida do jogo ao chegar.
"""
import json
import os
from collections import Counter
from pathlib import Path

# mapWorldId do catálogo -> nome do mapa do jogo
WORLD_MAPS = {'1010': 'World_L_A', '1011': 'World_L_B', '1110': 'World_D_A', '1111': 'World_D_B'}
ZONE_NAMES = {'1010': 'Verteron', '1110': 'Altgard', '1011': 'Mapa World_L_B', '1111': 'Mapa World_D_B'}

# nome no catálogo -> nome usado no assistente (quando o jogo já tem nome conhecido)
CATALOG_ALIASES = {'Odyle': 'Od'}


def map_scope(world_id):
    name = WORLD_MAPS.get(str(world_id))
    if not name:
        return None
    return f'/Game/Map/World/{name[:7]}/{name.lower()}/{name}'


def world_id_for_scope(scope):
    if not scope:
        return None
    tail = str(scope).rsplit('/', 1)[-1]
    for world_id, name in WORLD_MAPS.items():
        if name == tail:
            return world_id
    return None


def default_sources(base):
    base = Path(base)
    local = os.environ.get('LOCALAPPDATA', '')
    return [base / 'data' / 'questlog' / 'markers.json',
            Path(local) / 'Programs' / 'Gatherion' / 'questlog' / 'markers.json']


class ZoneCatalog:
    def __init__(self, rows):
        self.rows = [r for r in rows if r.get('mapType') == 'gatherable' and r.get('coordinates')]

    @classmethod
    def load(cls, base):
        for path in default_sources(base):
            if path.is_file():
                data = json.loads(path.read_text(encoding='utf-8-sig'))
                return cls(data['result']['data']), path
        raise FileNotFoundError('Catálogo de recursos (markers.json) não encontrado. '
                                'Coloque uma cópia em data/questlog/markers.json.')

    def zones(self):
        counts = Counter(str(r['mapWorldId']) for r in self.rows if str(r['mapWorldId']) in WORLD_MAPS)
        return [(world_id, ZONE_NAMES.get(world_id, world_id), count) for world_id, count in counts.most_common()]

    def resources(self, world_id):
        counts = Counter(r['name'] for r in self.rows if str(r['mapWorldId']) == str(world_id))
        return counts.most_common()

    def points(self, world_id, resource):
        out = []
        for r in self.rows:
            if str(r['mapWorldId']) != str(world_id) or r['name'] != resource:
                continue
            for c in r['coordinates']:
                if len(c) >= 2:
                    out.append((float(c[0]), -float(c[1]), float(c[2]) if len(c) >= 3 else None))
        return out


def import_zone(memory, catalog, world_id, resource):
    """Coloca os pontos da zona na memória como rota; devolve quantos entraram."""
    scope = map_scope(world_id)
    if scope is None:
        raise ValueError('Zona sem mapa conhecido do jogo.')
    name = CATALOG_ALIASES.get(resource, resource)
    added = 0
    for x, y, z in catalog.points(world_id, resource):
        if memory.add_route_node(scope, name, (x, y, z), route=resource):
            added += 1
    memory.save(force=True)
    return added
