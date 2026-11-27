"""Compara o personagem andando pelo clique do mapa (anima) e pelo bot (desliza).

Fase A (12 s): você usa o clique direito no mapa num ponto a ~2000 de distância e deixa andar.
Fase B: o bot manda ir ao recurso mais próximo (mesma chamada do teste) e grava 8 s.
Grava blocos do personagem, do componente de movimento (pawn+968), de rota (pawn+0xd20/0xd28).
Salva native_analysis/compare_move.json. Só a fase B envia ação (a mesma do TesteDeslocamento).
"""
import json, math, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.native_player import observe_player
from aion.native_flight import observe_flight_state

OUT = BASE / 'native_analysis' / 'compare_move.json'


def blocks(reader):
    with reader.process(4194304) as process:
        pawn = observe_player(process, reader.roots)['roles']['player']['address']
        cmc, = struct.unpack('<Q', process.read(pawn + 968, 8))
        pf, fo = struct.unpack('<QQ', process.read(pawn + 0xd20, 16))
        out = {'pawn': process.read(pawn, 0x3200).hex()}
        if cmc: out['cmc'] = process.read(cmc, 0x1200).hex()
        if pf: out['pathfind'] = process.read(pf, 0x3b0).hex()
        if fo: out['follow'] = process.read(fo, 0x378).hex()
        return out


def speed(reader, last):
    with reader.process(2097152) as process:
        p = observe_flight_state(process, reader.roots, with_position=True)['position']['position']
    now = time.monotonic()
    v = math.dist(p[:2], last[0][:2]) / (now - last[1]) if last else 0.0
    return (p, now), v


def record(reader, seconds, label):
    rows, last = [], None
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        last, v = speed(reader, last)
        rows.append({'t': round(time.monotonic(), 2), 'speed': round(v, 1), **blocks(reader)})
        print(f'  [{label}] velocidade={v:.0f}')
        time.sleep(0.4)
    return rows


def main():
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window)
    print('>>> FASE A: abra o mapa e clique com o botão direito num ponto a ~2000 de distância,')
    print('>>> feche o mapa e deixe ele andar. Gravando em 4 segundos, por 12 segundos...')
    time.sleep(4)
    a = record(reader, 12, 'mapa')
    input('>>> FASE A concluída. Pare o personagem longe de um recurso e pressione ENTER para a FASE B (bot)...')
    transport = MacroTransport(reader)
    snapshot = transport.snapshot()
    with reader.process(2097152) as process:
        start = observe_flight_state(process, reader.roots, with_position=True)['position']['position']
    report = reader.gather_sources()
    rows = [r for r in report.get('targets', ()) if r.get('position', {}).get('position_observed')]
    goal = tuple(min(rows, key=lambda r: math.dist(r['position']['position'], start))['position']['position'])
    b = []
    if '--skip-b' not in sys.argv:
        reply = transport.auto_move(snapshot, goal, execute=True, map_mode=True)
        print('Bot enviado:', reply.get('auto_move_dispatched'))
        b = record(reader, 8, 'bot')
        input('>>> FASE B concluída. Afaste o personagem de novo e pressione ENTER para a FASE C (pulsos)...')
    # FASE C: entrada de jogador (AddMovementInput) contínua em direção ao recurso.
    import threading
    snapshot = transport.snapshot()
    with reader.process(2097152) as process:
        start = observe_flight_state(process, reader.roots, with_position=True)['position']['position']
    dx, dy = goal[0] - start[0], goal[1] - start[1]; n = math.hypot(dx, dy) or 1.0
    direction = (dx / n, dy / n, 0.0)
    def pulses():
        for _ in range(4):
            try: transport.movement_pulse(snapshot, direction, duration_ms=1500, execute=True)
            except Exception as exc: print('pulso:', exc); break
    t = threading.Thread(target=pulses); t.start()
    c = record(reader, 6, 'pulso')
    t.join()
    OUT.write_text(json.dumps({'map': a, 'bot': b, 'pulse': c}), 'utf-8')
    print('Salvo em', OUT)


if __name__ == '__main__':
    main()
