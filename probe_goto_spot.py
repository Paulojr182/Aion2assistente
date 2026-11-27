"""Teste: ir até o recurso mais próximo como jogador, seguindo a rota do jogo, e coletar.

  python probe_goto_spot.py --plan-only          -> só mostra a rota (não move)
  python probe_goto_spot.py --collect [--ride] [--sprint]
Salva native_analysis/goto_spot_test.json (trilha completa para calibração).
"""
import argparse, json, math, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window, send
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.player_nav import PlayerNavigator


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--collect', action='store_true')
    ap.add_argument('--plan-only', action='store_true')
    ap.add_argument('--ride', action='store_true')
    ap.add_argument('--sprint', action='store_true')
    ap.add_argument('--reach', type=float, default=110.0)
    a = ap.parse_args()
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window)
    transport = MacroTransport(reader)
    nav = PlayerNavigator(transport, reader, window, send_axis=send, ride=a.ride, sprint=a.sprint)
    start = nav.position()
    report = reader.gather_sources()
    rows = [r for r in report.get('targets', ()) if r.get('position', {}).get('position_observed')]
    if not rows: raise SystemExit('Nenhum recurso visível.')
    target = min(rows, key=lambda r: math.dist(r['position']['position'], start))
    goal = tuple(target['position']['position'])
    print('Destino:', target['source']['name'], 'distância', round(math.dist(start[:2], goal[:2])))
    out = BASE / 'native_analysis' / 'goto_spot_test.json'
    log = {'goal': goal, 'name': target['source']['name']}
    if a.plan_only:
        log['path'] = nav.plan(goal)
        for p in log['path']: print('   ', [round(v) for v in p])
        out.write_text(json.dumps(log, indent=1, default=str), 'utf-8'); print('Salvo em', out); return
    try:
        log['arrived'] = nav.go(goal, reach=a.reach)
    finally:
        log['trace'] = nav.trace; log['per_send'] = nav.per_send
        out.write_text(json.dumps(log, indent=1, default=str), 'utf-8')
    if log['arrived'] and a.collect:
        time.sleep(0.6)
        print('Coleta enviada:', transport.collect(transport.snapshot()))
    print('Salvo em', out)


if __name__ == '__main__':
    main()
