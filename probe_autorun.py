"""Teste da corrida automática do jogo (ação Move_AutoForward), como o auto ataque usa Macro/Tab.

  python probe_autorun.py            -> só valida (não move)
  python probe_autorun.py --execute  -> liga a corrida, grava 2,5 s, desliga e confere a parada
Grava velocidade e aceleração (entrada de jogador) em native_analysis/autorun_test.json.
"""
import argparse, json, math, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.native_player import observe_player
from aion.native_flight import observe_flight_state


def sample(reader):
    with reader.process(2097152) as process:
        st = observe_flight_state(process, reader.roots, with_position=True)
        pawn = observe_player(process, reader.roots)['roles']['player']['address']
        cmc, = struct.unpack('<Q', process.read(pawn + 968, 8))
        acc = struct.unpack('<dd', process.read(cmc + 0x318, 16)) if cmc else (0, 0)
        requested = process.read(cmc + 0x590, 1)[0] if cmc else None
    return st['position']['position'], st['movement']['MovementMode'], acc, requested


def watch(reader, seconds, label, rows):
    last = None
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        p, mode, acc, req = sample(reader)
        now = time.monotonic()
        v = math.dist(p[:2], last[0][:2]) / (now - last[1]) if last else 0.0
        last = (p, now)
        rows.append({'phase': label, 't': round(now, 2), 'pos': p, 'speed': round(v, 1), 'mode': mode,
                     'acceleration': [round(a, 1) for a in acc], 'requested_velocity': req})
        print(f'  [{label}] velocidade={v:.0f} aceleração={math.hypot(*acc):.0f} velocidade_imposta={req} modo={mode}')
        time.sleep(0.25)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args()
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window)
    transport = MacroTransport(reader)
    snapshot = transport.snapshot()
    rows = []
    out = BASE / 'native_analysis' / ('autorun_test_exec.json' if a.execute else 'autorun_test.json')
    try:
        reply = transport.autorun_toggle(snapshot, execute=a.execute)
        print('Resposta:', {k: reply.get(k) for k in ('probe_result', 'autorun_validated', 'autorun_stage', 'autorun_dispatched', 'failure_stage')})
        if a.execute:
            watch(reader, 2.0, 'corrida', rows)
            def moving():
                recent = [r['speed'] for r in rows[-4:]]
                return sum(recent) / len(recent) > 100
            # Parada 1: apertar a corrida automática de novo, após 1 s.
            time.sleep(1.0)
            off = transport.autorun_toggle(transport.snapshot(), execute=True)
            print('Parada 1 (corrida automática de novo) enviada:', off.get('autorun_dispatched'))
            watch(reader, 1.5, 'parada1', rows)
            if moving():
                # Parada 2: toque de W (Move_Forward) e solta, como o jogador.
                from probe_axis_pulse import send
                base = BASE
                bindings = reader.bindings('Move_Forward')
                artifact = reader.load('native/probe_build.json')['artifacts']['axis_pulse']
                end = time.monotonic() + 0.3
                while time.monotonic() < end:
                    send(reader, window, base, artifact, bindings, 'Move_Forward', 1.0, True)
                    time.sleep(0.03)
                send(reader, window, base, artifact, bindings, 'Move_Forward', 0.0, True)
                send(reader, window, base, artifact, bindings, 'Move_Forward', 0.0, True, stop=True)
                print('Parada 2 (toque de W) enviada')
                watch(reader, 1.5, 'parada2', rows)
            print('RESULTADO:', 'AINDA CORRENDO' if moving() else 'PAROU')
    finally:
        out.write_text(json.dumps({'rows': rows}, indent=1, default=str), 'utf-8')
        print('Salvo em', out)


if __name__ == '__main__':
    main()
