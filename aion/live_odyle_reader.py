"""Resource selection from the already-running local read-only service."""
from datetime import datetime, timezone
from dataclasses import dataclass
import json
import math
from pathlib import Path
import uuid
import time

from .friendly_names import GATHER_NAME_MAP, resolve_gather_name
from .local_pipe import PipeAPI, path


class ReaderDisconnected(RuntimeError):
    pass


class ResourceReadInterrupted(RuntimeError):
    pass


class ReaderRequestFailed(RuntimeError):
    pass


def resource_name(source, profession):
    if profession == 'Od':
        return 'Od'
    if source.casefold() == 'gather_gemstone_lv1_rare_002_f':
        return 'Diamante'
    return resolve_gather_name(source)


RESOURCE_CHOICES = frozenset(
    resource_name(source, '') for source in GATHER_NAME_MAP
)


@dataclass(frozen=True)
class ResourceNode:
    name: str
    position: tuple
    distance: float
    reach: float
    rise: float
    available: bool
    key: tuple | None = None

    @property
    def point(self):
        return self.position[:2]

    @property
    def visit_key(self):
        return self.point if self.name == 'Od' else (*self.point, self.name)


class LiveOdyleReader:
    def __init__(self, manifest, pid):
        self.manifest = Path(manifest)
        self.pid = pid
        self.name = None
        self.session = None

    def request(self, task, *, check=None):
        api = PipeAPI(kind='read_only')
        try:
            channel = api.connect_client(self.name) if check is None else api.connect_client(self.name, check=check)
        except OSError as exc:
            if getattr(exc, 'winerror', None) == 5:
                raise RuntimeError('O Windows negou acesso ao canal do leitor de recursos.') from exc
            raise ReaderDisconnected('O leitor antigo de recursos esta desconectado.') from exc
        try:
            ident = uuid.uuid4().hex
            api.send(channel, json.dumps({'id': ident, 'task': task}).encode('utf-8'))
            timeout = 4 if task == 'contextual' else 45
            response = json.loads(api.receive(channel, 65536, timeout=timeout, check=check).decode('utf-8'))
            if response.get('id') != ident:
                raise RuntimeError('Resposta de outra consulta do leitor.')
            api.send(channel, b'ACK')
        finally:
            api.k.CloseHandle(channel)
        if response.get('ok') is not True or not isinstance(response.get('data'), dict):
            message = response.get('error') or 'O leitor nao conseguiu obter os recursos atuais.'
            if task in ('gather_odyle', 'contextual'):
                if response.get('error_code') == 299 or message.startswith('[Errno 299] ReadProcessMemory'):
                    raise ResourceReadInterrupted('Leitura parcial de recursos (299).')
                if (response.get('error_type') in ('SceneChanged', 'RegistryChanged', 'NamePoolChanged')
                        or message == 'Quantidade de nós alcançáveis diverge da contagem ativa.'):
                    raise ResourceReadInterrupted('Os recursos mudaram durante a leitura.')
            raise ReaderRequestFailed(message)
        return response['data']

    def connect(self, *, require_resource_selection=False):
        try:
            manifest = json.loads(self.manifest.read_text(encoding='utf-8-sig'))
            if manifest.get('read_only') is not True:
                raise ValueError()
            self.name = manifest['pipe_name']
            path(self.name, 'read_only')
            started = datetime.fromisoformat(manifest['started_utc'].replace('Z', '+00:00'))
            lifetime = manifest.get('max_lifetime_seconds', 1800)
            age = (datetime.now(timezone.utc) - started).total_seconds()
            if type(lifetime) is not int or not 0 <= age < min(lifetime, 1800):
                raise ValueError('Sessao expirada.')
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ReaderDisconnected('O leitor de recursos nao tem uma sessao ativa.') from exc
        status = self.request('status')
        if status.get('game_pid') != self.pid or status.get('attacks') is not False or not status.get('session'):
            raise RuntimeError('O leitor de recursos nao corresponde ao jogo aberto.')
        if status.get('odyle_budget_per_request') is not True:
            raise ReaderDisconnected('A sessao aberta usa a versao anterior do leitor. Clique em Conectar.')
        if require_resource_selection and (status.get('visual_resource_selection') is not True
                                           or status.get('visual_prompt_keys') is not True):
            raise ReaderDisconnected('O leitor aberto usa a versao anterior. Clique em Conectar.')
        self.session = status['session']

    def snapshot(self, *, cancelled=None, sleep=time.sleep):
        def check():
            if cancelled():
                raise RuntimeError('Coleta interrompida.')

        for attempt in range(4):
            try:
                if cancelled is None:
                    report = self.request('gather_odyle')
                else:
                    check()
                    report = self.request('gather_odyle', check=check)
            except ResourceReadInterrupted:
                if attempt == 3:
                    raise
                sleep(.3 * (attempt + 1))
            else:
                break
        if report.get('session') != self.session or report.get('game_actions_executed') is not False:
            raise RuntimeError('A sessao do leitor mudou. Reconecte a coleta visual.')
        return report

    def available(self):
        report = self.snapshot()
        points = report.get('points')
        if (not isinstance(points, list) or len(points) > 128
                or any(not isinstance(point, list) or len(point) != 2 or not coordinates((*point, 0))
                       for point in points)):
            raise ValueError('O leitor retornou coordenadas de Od invalidas.')
        return [tuple(point) for point in points]

    def nearest(self, resting, eligible):
        return next((point for point in self.available() if point not in resting and eligible(point)), None)

    def still_present(self, point):
        return point in self.available()

    def confirm_prompt(self, key, *, check):
        if not resource_key(key):
            return False
        try:
            data = self.request('contextual', check=check)
        except (OSError, ValueError, ReaderDisconnected, ReaderRequestFailed, ResourceReadInterrupted):
            return False
        verified = data.get('verified_at')
        selected = data.get('selected_key')
        return (data.get('session') == self.session and data.get('game_actions_executed') is False
                and data.get('prompt_verified') is True and data.get('dispatch_eligible') is True
                and data.get('selection_enabled') is True and data.get('resolved_action') in (197, 200)
                and resource_key(selected) and tuple(selected) == tuple(key)
                and type(verified) in (int, float) and 0 <= time.monotonic() - verified <= 1.25)

    def resources(self, **kwargs):
        report = self.snapshot(**kwargs)
        rows, catalog = report.get('resources'), report.get('resource_names')
        if rows is None or catalog is None:
            raise ReaderDisconnected('O leitor aberto usa a versao anterior. Clique em Conectar.')
        if (not isinstance(rows, list) or len(rows) > 256
                or not isinstance(catalog, list) or len(catalog) > 512
                or any(not isinstance(name, str) or not 0 < len(name) <= 150 for name in catalog)):
            raise ValueError('Lista de recursos invalida.')
        nodes = []
        for row in rows:
            if (not isinstance(row, list) or len(row) not in (6, 7)
                    or not isinstance(row[0], str) or not 0 < len(row[0]) <= 150
                    or not coordinates(row[1]) or not coordinates(row[2:5])
                    or row[2] < 0 or row[3] <= 0 or type(row[5]) is not bool
                    or (len(row) == 7 and not resource_key(row[6]))):
                raise ValueError('O leitor retornou um recurso invalido.')
            key = tuple(row[6]) if len(row) == 7 else None
            nodes.append(ResourceNode(row[0], tuple(row[1]), *row[2:6], key=key))
        return nodes, tuple(catalog)


def observed_resources(report):
    player = report.get('player_position', {})
    here = player.get('position')
    world = player.get('world')
    if not report.get('player_present') or not player.get('position_observed') or not coordinates(here) or not world:
        return []
    nodes = {}
    for row in report.get('targets', ()):
        position = row.get('position', {})
        goal = position.get('position')
        reach = row.get('interaction_range_engine_units', 0)
        if (position.get('world') != world or not position.get('position_observed') or not coordinates(goal)
                or type(reach) is not int or not 0 < reach <= 1e7):
            continue
        name = resource_name(row.get('source', {}).get('name', ''), row.get('profession'))
        point = tuple(round(axis, 1) for axis in goal)
        item = [name, list(point), round(math.dist(here, goal), 1), reach, round(goal[2] - here[2], 1),
                row.get('mastery_requirement_met') is True]
        if resource_key(row.get('object_key')):
            item.append(list(row['object_key']))
        if (name, point) not in nodes or item[5]:
            nodes[name, point] = item
    return sorted(nodes.values(), key=lambda row: (row[2], row[0], row[1]))[:256]


def observed_odyle(report):
    player = report.get('player_position', {})
    here = player.get('position')
    if not report.get('player_present') or not player.get('position_observed') or not coordinates(here):
        return []
    world = player.get('world')
    if not world:
        return []
    points = {}
    for row in report.get('targets', ()):
        position = row.get('position', {})
        goal = position.get('position')
        if (row.get('profession') != 'Od' or row.get('mastery_requirement_met') is not True
                or position.get('world') != world or not position.get('position_observed')
                or not coordinates(goal)):
            continue
        point = tuple(round(axis, 1) for axis in goal[:2])
        distance = math.dist(here, goal)
        points[point] = min(distance, points.get(point, math.inf))
    return sorted(points, key=lambda point: (points[point], point))


def coordinates(point):
    return (isinstance(point, (tuple, list)) and len(point) == 3
            and all(type(axis) in (int, float) and math.isfinite(axis) and abs(axis) <= 1e7 for axis in point))


def resource_key(key):
    return (isinstance(key, (tuple, list)) and len(key) == 3
            and all(type(value) is int for value in key) and key[0] in (1, 2)
            and 0 < key[1] < (1 << (32 if key[0] == 1 else 64)) and 0 <= key[2] < 256)
