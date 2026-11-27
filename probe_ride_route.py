"""Monta no pet (C) e usa a rota do jogo até o recurso mais próximo - igual ao clique no mapa.

Tudo em segundo plano: deixe o mouse FORA do jogo. Salva native_analysis/ride_route_test.json.
"""
import ctypes, json, math, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.native_flight import observe_flight_state
from probe_path_accel import bool_props


def disable_quick_edit():
    k = ctypes.windll.kernel32; h = k.GetStdHandle(-10); mode = ctypes.c_uint32()
    if k.GetConsoleMode(h, ctypes.byref(mode)): k.SetConsoleMode(h, (mode.value & ~0x40) | 0x80)


def position(reader):
    with reader.process(2097152) as process:
        return observe_flight_state(process, reader.roots, with_position=True)['position']['position']


def main():
    disable_quick_edit()
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window)
    transport = MacroTransport(reader)
    start = position(reader)
    rows = [r for r in reader.gather_sources().get('targets', ()) if r.get('position', {}).get('position_observed')]
    if not rows: raise SystemExit('Nenhum recurso visível.')
    target = min(rows, key=lambda r: math.dist(r['position']['position'], start))
    goal = tuple(target['position']['position'])
    print('Destino:', target['source']['name'], 'a', round(math.dist(start[:2], goal[:2])))
    print('>>> TIRE O MOUSE DE CIMA DO JOGO agora. Começando em 3 s...')
    time.sleep(3)
    log = {'goal': goal, 'samples': []}
    r = transport.button_action(transport.snapshot(), 'Move_Ride')
    print('Montaria (C) enviada:', r.get('autorun_dispatched'))
    log['ride'] = r.get('autorun_dispatched')
    time.sleep(2.5)
    cmc, props = bool_props(reader)
    accel = next((p for p in props if p['name'].endswith('bUseAccelerationForPaths') and p['mask']), None)
    flag = (accel['offset'], accel['mask'], 1) if accel else None
    print('Opção de aceleração da rota:', accel and (accel['name'], accel['value']))
    reply = transport.auto_move(transport.snapshot(), goal, execute=True, flag=flag)
    print('Rota enviada:', reply.get('auto_move_dispatched'), '| opção antes/depois:', reply.get('flag_before'), '->', reply.get('flag_after'))
    end = time.monotonic() + 15
    while time.monotonic() < end:
        d = math.dist(position(reader)[:2], goal[:2]); log['samples'].append(round(d))
        print(f'   distância={d:.0f}')
        if d < 120: print('Chegou.'); break
        time.sleep(0.5)
    if accel:
        here = position(reader)
        r = transport.auto_move(transport.snapshot(), tuple(here), execute=True,
                                flag=(accel['offset'], accel['mask'], accel['value']), flag_only=True)
        print('Opção restaurada:', r.get('flag_after'))
    out = BASE / 'native_analysis' / 'ride_route_test.json'
    out.write_text(json.dumps(log, indent=1, default=str), 'utf-8')
    print('Salvo em', out)


if __name__ == '__main__':
    main()
