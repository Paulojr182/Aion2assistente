"""Teste isolado do inicio de auto-movimento por coordenadas (estado 2).
Por padrao somente valida; --execute pede um destino 600 unidades em X.
Nao coleta, nao monta e nao usa a rota legada MoveToLocation diretamente.
"""
import argparse
import json
import math
import struct
import time
from pathlib import Path
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.native_player import observe_player
from probe_auto_move import position

BASE = Path(__file__).resolve().parent

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    pid = find_pid()
    reader = MacroReader(BASE, pid, find_window(pid))
    transport = MacroTransport(reader)
    start, _ = position(reader)
    goal = (start[0] + 600.0, start[1], start[2])
    report = {'execute': args.execute, 'start': start, 'goal': goal, 'samples': []}
    out = BASE / 'native_analysis' / ('map_position_test_exec.json' if args.execute else 'map_position_test_validate.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    def save():
        out.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    try:
        report['validation'] = transport.auto_move(transport.snapshot(), goal, execute=False, map_position=True)
        if not report['validation'].get('auto_move_validated'):
            raise RuntimeError('Validacao recusada: ' + str(report['validation']))
        print('Validacao OK (assinaturas, personagem parado e combate inativo).', flush=True)
        if not args.execute:
            return
        print('Destino: 600 unidades em X. Tire o mouse do jogo; enviando em 3 segundos.', flush=True)
        time.sleep(3)
        report['reply'] = transport.auto_move(transport.snapshot(), goal, execute=True, map_position=True)
        print('Pedido aceito pela funcao; acompanhando por 10 segundos.', flush=True)
        started = time.monotonic()
        while time.monotonic() - started < 10:
            pos, mode = position(reader)
            with reader.process(2 << 20) as process:
                pawn = observe_player(process, reader.roots)['roles']['player']['address']
                state = process.read(pawn + 0x1760, 0x1E0)
            sample = {'t': round(time.monotonic() - started, 3), 'position': pos,
                'distance_xy': math.dist(pos[:2], goal[:2]), 'movement_mode': mode,
                'auto_state': state[0], 'mode_1881': state[0x121], 'pawn_1760': state.hex()}
            report['samples'].append(sample)
            save()
            print('Distancia: %.0f | estado: %d' % (sample['distance_xy'], sample['auto_state']), flush=True)
            time.sleep(0.4)
        report['final_distance_xy'] = report['samples'][-1]['distance_xy']
        print('Observe se houve animacao normal e se manteve a posicao; esses pontos exigem confirmacao visual.')
    except Exception as exc:
        report['error'] = str(exc)
        raise
    finally:
        save()
        print('Salvo em', out)

if __name__ == '__main__':
    main()
