"""Teste isolado do deslocamento automático do jogo (mesmo do clique direito no mapa).

  python probe_auto_move.py                 -> só valida (não move)
  python probe_auto_move.py --execute       -> manda ir ao recurso de coleta mais próximo
  python probe_auto_move.py --execute --dx 1500   -> manda ir 1500 unidades a leste
Acompanha a posição por 15 s e salva native_analysis/auto_move_test.json.
"""
import argparse, json, math, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.native_flight import observe_flight_state


def position(reader):
    with reader.process(2097152) as process:
        s = observe_flight_state(process, reader.roots, with_position=True)
    return s['position'].get('position'), s['movement']['MovementMode']


def route_state(reader):
    import struct
    from aion.native_player import observe_player
    with reader.process(2097152) as process:
        pawn = observe_player(process, reader.roots)['roles']['player']['address']
        pf, fo = struct.unpack('<QQ', process.read(pawn + 0xd20, 16))
        out = {}
        if pf:
            out['pathfind_status'] = struct.unpack('<I', process.read(pf + 0x50, 4))[0]
            out['pathfind_dest'] = [round(v) for v in struct.unpack('<ddd', process.read(pf + 0xd0, 24))]
        if fo:
            out['follow_state'] = struct.unpack('<I', process.read(fo + 0xf8, 4))[0]
            out['mode_1881'] = process.read(pawn + 0x1881, 1)[0]
            out['follow_segment'] = struct.unpack('<I', process.read(fo + 0x260, 4))[0]
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--execute', action='store_true')
    ap.add_argument('--dx', type=float)
    ap.add_argument('--focus-wait', type=int, default=0)
    ap.add_argument('--map-mode', action='store_true')
    a = ap.parse_args()
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window)
    transport = MacroTransport(reader)
    snapshot = transport.snapshot()
    start, mode = position(reader)
    if a.dx is not None:
        goal = (start[0] + a.dx, start[1], start[2]); label = f'{a.dx:+.0f} em X'
    else:
        report = reader.gather_sources()
        rows = [r for r in report.get('targets', ()) if r.get('position', {}).get('position_observed')]
        if not rows: raise SystemExit('Nenhum recurso de coleta visível.')
        row = min(rows, key=lambda r: math.dist(r['position']['position'], start))
        goal = tuple(row['position']['position']); label = row['source']['name']
    print('Posição:', [round(v) for v in start], 'modo', mode)
    print('Destino:', label, [round(v) for v in goal], 'distância', round(math.dist(start, goal)))
    if a.execute and a.focus_wait:
        for i in range(a.focus_wait, 0, -1):
            print(f'>>> CLIQUE NA JANELA DO JOGO AGORA (deixe o jogo em foco). Enviando em {i}s...')
            time.sleep(1)
        import ctypes
        print('Jogo em foco no envio:', ctypes.windll.user32.GetForegroundWindow() == window)
        snapshot = transport.snapshot()
    out = BASE / 'native_analysis' / ('auto_move_test_exec.json' if a.execute else 'auto_move_test.json')
    try:
        reply = transport.auto_move(snapshot, goal, execute=a.execute, map_mode=a.map_mode)
    except Exception as exc:
        import traceback
        out.write_text(json.dumps({'start': start, 'goal': goal, 'label': label, 'error': traceback.format_exc()}, indent=1, default=str), 'utf-8')
        raise
    print('Resposta:', {k: reply.get(k) for k in ('probe_result', 'auto_move_validated', 'auto_move_stage', 'auto_move_dispatched', 'auto_move_mode_before', 'failure_stage')})
    samples = []
    if a.execute:
        end = time.monotonic() + 15
        try:
            while time.monotonic() < end:
                p, m = position(reader)
                samples.append({'t': round(time.monotonic(), 2), 'pos': p, 'mode': m, 'dist': math.dist(p, goal)})
                print(f"  dist={samples[-1]['dist']:.0f} modo={m}")
                samples[-1]['route'] = route_state(reader)
                print('    rota:', samples[-1]['route'])
                time.sleep(0.5)
        except Exception as exc:
            print('Erro durante o acompanhamento:', exc)
            samples.append({'error': str(exc)})
    out.write_text(json.dumps({'start': start, 'goal': goal, 'label': label, 'reply': reply, 'samples': samples}, indent=1, default=str), 'utf-8')
    print('Salvo em', out)


if __name__ == '__main__':
    main()
