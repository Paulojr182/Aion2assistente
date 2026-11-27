"""Teste da rotina de coleta como jogador (vai, para no F, coleta até esgotar, autodefesa).

  python probe_gather_routine.py [--spots 3] [--ride] [--sprint]
Para a qualquer momento com Ctrl+C. Salva native_analysis/gather_routine_test.json.
"""
import argparse, json, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.route_nav import RouteNavigator
from aion.gather_routine import GatherRoutine

events = []
OUT_LOG = BASE / 'native_analysis' / 'gather_routine_log.jsonl'
def write(entry):
    with OUT_LOG.open('a', encoding='utf-8') as f: f.write(json.dumps(entry, default=str, ensure_ascii=False) + chr(10))
def log(msg):
    stamp = time.strftime('%H:%M:%S'); print(stamp, msg); events.append(f'{stamp} {msg}')
    write({'t': stamp, 'evento': msg})

import ctypes
_k = ctypes.windll.kernel32; _h = _k.GetStdHandle(-10); _m = ctypes.c_uint32()
if _k.GetConsoleMode(_h, ctypes.byref(_m)): _k.SetConsoleMode(_h, (_m.value & ~0x40) | 0x80)
ap = argparse.ArgumentParser()
ap.add_argument('--spots', type=int, default=0, help='0 = sem limite (farm continuo)')
ap.add_argument('--radius', type=float, default=0, help='raio maximo a partir de onde comecou; 0 = sem limite')
ap.add_argument('--ride', action='store_true')
ap.add_argument('--flight', action='store_true', help='Voo por pulsos: continuo desativado.')
ap.add_argument('--sprint', action='store_true')
a = ap.parse_args()
OUT_LOG.write_text('', 'utf-8')
pid = find_pid(); window = find_window(pid)
reader = MacroReader(BASE, pid, window)
transport = MacroTransport(reader)
nav = RouteNavigator(transport, reader, log=log, ride=a.ride, flight=a.flight)
routine = GatherRoutine(nav, transport, reader, log=log)
routine.debug = lambda kind, value: write({'t': round(time.monotonic(), 2), kind: value})
out = BASE / 'native_analysis' / 'gather_routine_test.json'
try:
    stats = routine.run(max_spots=a.spots or None, radius=a.radius or None)
    log(f'Fim: {stats}')
except KeyboardInterrupt:
    log('Interrompido pelo usuário.')
finally:
    try: nav.release_all()
    except Exception: pass
    try: nav.set_running(False)
    except Exception: pass
    try: transport.stop_macro(force=True)
    except Exception: pass
    out.write_text(json.dumps({'events': events, 'stats': routine.stats, 'trace': nav.trace[-400:], 'flight_preparation': nav.flight_preparation[-100:], 'send_receipts': nav.send_receipts[-20:]}, indent=1, default=str), 'utf-8')
    print('Salvo em', out)
