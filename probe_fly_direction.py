"""Teste de DIRECAO no voo (mouse fora, sem escrita): pulso curto AddMovementInput para virar o corpo,
depois corrida automatica 1.5s; mede o rumo real. Tenta +90 e -90 graus do rumo atual.
Salva native_analysis/fly_direction_test.json."""
import json, math, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport

def main():
    out = BASE / 'native_analysis' / 'fly_direction_test.json'; log = {'rodadas': []}
    print('Teste de DIRECAO no voo. Deixe o MOUSE FORA do jogo. Pode comecar no chao.')
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window); tr = MacroTransport(reader)
    def st():
        s = reader.flight_state(); return s['movement']['MovementMode'], tuple(s['position']['position'])
    def bearing(a, b): return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    def wrap(d): return (d + 180) % 360 - 180
    try:
        m, p = st()
        if m != 5:
            tr.flight_takeoff(tr.snapshot())
            for _ in range(30):
                time.sleep(0.2); m, p = st()
                if m == 5: break
            if m != 5: raise SystemExit('Nao entrou em voo.')
            tr.button_action(tr.snapshot(), 'Move_FlyUp'); time.sleep(0.8); tr.button_action(tr.snapshot(), 'Move_FlyUp', release=True)
            time.sleep(1.0)
        # rumo de referencia: corrida curta
        _, a = st(); tr.autorun_toggle(tr.snapshot()); time.sleep(1.2); tr.autorun_toggle(tr.snapshot()); time.sleep(0.5); _, b = st()
        ref = bearing(a, b); log['rumo_inicial'] = round(ref, 1); print('Rumo inicial da corrida:', round(ref, 1))
        for giro in (90, -90, 180):
            alvo = ref + giro; r = math.radians(alvo)
            m, a = st()
            if m != 5: print('Perdeu o voo.'); break
            tr.flight_movement_pulse(tr.snapshot(), (math.cos(r), math.sin(r), 0.0), duration_ms=60)
            time.sleep(0.3); _, a = st()
            tr.autorun_toggle(tr.snapshot()); time.sleep(1.5); tr.autorun_toggle(tr.snapshot()); time.sleep(0.5)
            m, b = st(); real = bearing(a, b)
            row = {'giro_pedido': giro, 'alvo': round(wrap(alvo), 1), 'real': round(real, 1), 'erro': round(wrap(real - alvo), 1),
                   'andou': round(math.dist(a[:2], b[:2])), 'modo': m}
            log['rodadas'].append(row); print(row, flush=True); ref = real
            time.sleep(1.1)
    except Exception as exc:
        log['erro'] = str(exc); print('Erro:', exc)
    finally:
        out.write_text(json.dumps(log, indent=1, default=str), 'utf-8'); print('Salvo em', out)

if __name__ == '__main__':
    main()
