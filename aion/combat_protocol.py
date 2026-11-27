"""Separate closed control channel. The existing diagnostic pipe stays read-only."""
import json,re,uuid
from .local_pipe import PipeAPI

SCAN_TASKS = {'scan_targets': None, 'scan_mobs': 'combat', 'scan_gatherables': 'gathering'}
SHUGO_TASKS = frozenset(('shugo_status', 'shugo_enter', 'shugo_select_cards', 'shugo_redeem',
                        'shugo_exit', 'shugo_finish', 'shugo_start_combat'))
TASKS=frozenset(('status','start','start_gather','start_quests','defend','watch_defense','stop','shutdown',
                 *SCAN_TASKS, *SHUGO_TASKS))

def parse_request(raw):
    if type(raw) is not bytes or not 1<=len(raw)<=512:raise ValueError('Solicitação de combate inválida.')
    value=json.loads(raw.decode('utf-8'))
    if (type(value) is not dict or type(value.get('id')) is not str
        or not re.fullmatch('[0-9a-f]{32}',value['id']) or type(value.get('task')) is not str or value['task'] not in TASKS):
        raise ValueError('Solicitação fora do protocolo de combate.')
    if value['task'] == 'defend':
        if (set(value) - {'id', 'task', 'attacker', 'target', 'visual'}
                or not valid_attacker(value.get('attacker'))
                or ('target' in value and not valid_target(value['target']))
                or ('visual' in value and type(value['visual']) is not bool)):
            raise ValueError('Agressor inválido para autodefesa.')
    elif set(value) != {'id', 'task'}:
        raise ValueError('Solicitação fora do protocolo de combate.')
    return value

def valid_attacker(value):
    return isinstance(value, str) and re.fullmatch(r"[a-zA-ZÀ-ÿ0-9][a-zA-ZÀ-ÿ0-9 '\-]{2,65}", value) is not None


def valid_target(value):
    return (isinstance(value, (list, tuple)) and len(value) == 2
            and all(type(part) is int and 0 < part <= 0x7fffffff for part in value))


def request(name,task, *, attacker=None, target=None, visual=False):
    if task not in TASKS:raise ValueError('Comando de combate inválido.')
    if (task == 'defend' and not valid_attacker(attacker)) or (task != 'defend' and attacker is not None):
        raise ValueError('Agressor inválido para autodefesa.')
    if target is not None and (task != 'defend' or not valid_target(target)):
        raise ValueError('Alvo inválido para autodefesa.')
    if type(visual) is not bool or (visual and task != 'defend'):
        raise ValueError('Origem inválida para autodefesa.')
    api=PipeAPI(kind='combat');channel=api.connect_client(name)
    try:
        identifier=uuid.uuid4().hex
        command = {'id':identifier,'task':task}
        if attacker is not None:
            command['attacker'] = attacker
        if target is not None:
            command['target'] = target
        if visual:
            command['visual'] = True
        api.send(channel,json.dumps(command).encode('utf-8'))
        timeout = 55 if task == 'shugo_finish' else (30 if task == 'scan_targets' or task in SHUGO_TASKS else 6)
        response=json.loads(api.receive(channel,65536,timeout=timeout).decode('utf-8'))
        if response.get('id')!=identifier:raise RuntimeError('Resposta de outro comando.')
        api.send(channel,b'ACK')
        if response.get('ok') is not True:raise RuntimeError(response.get('error','Comando não confirmado.'))
        return response['data']
    finally:api.k.CloseHandle(channel)
