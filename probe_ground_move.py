"""Validate, or explicitly send, one bounded ground movement pulse (AddMovementInput).

Without --execute only the guarded native validation runs. No retries, no desktop input.
"""
import argparse
import json
import math
from pathlib import Path
import time
from aion.macro_reader import MacroReader
from aion.native_flight import observe_flight_state
from aion.native_movement import make_movement_packet
from aion.background_probe import probe_thread
from probe_axis_pulse import find_window


def run(base, pid, window, *, angle_deg=0.0, duration_ms=200, pulses=1, execute=False):
    if not 1 <= pulses <= 10:
        raise ValueError('Número de pulsos fora do limite (1-10).')
    direction = (math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg)), 0.0)
    reader = MacroReader(base, pid, window)
    snapshot = reader.snapshot()
    if (snapshot.player_health <= 0 or snapshot.macro_active
            or snapshot.target is not None and snapshot.target.eligible and snapshot.target.health > 0):
        raise ValueError('Personagem morto, macro ou alvo de combate ativo.')
    bindings = reader.bindings('Action')
    profile = reader.movement_profile()
    artifact = reader.load('native/probe_build.json')['artifacts']['movement_cycle']
    with reader.process(8388608) as process:
        before = observe_flight_state(process, reader.roots, with_position=True)
    if not before['position'].get('position_observed'):
        raise ValueError('Posição inicial indisponível.')
    if before['movement']['MovementMode'] != 1:
        raise ValueError('Personagem precisa estar no chão (MovementMode 1).')
    result = {'direction': direction, 'duration_ms': duration_ms, 'pulses_requested': pulses, 'before': before,
              'replies': [], 'samples': [], 'approved_in_game': False}

    def send(do_execute):
        packet = make_movement_packet(bindings, profile, session=reader.session, direction=direction,
                                      duration_ms=duration_ms, execute=do_execute)
        with reader.process(8388608) as process:
            return probe_thread(process, window, base / 'native' / artifact['filename'], artifact['sha256'],
                                packet=packet, protocol='movement')

    validation = send(False)
    result['validation'] = validation
    if not validation.get('movement_validated'):
        result['ok'] = False
        return result
    if not execute:
        result['ok'] = True
        return result
    for _ in range(pulses):
        reply = send(True)
        result['replies'].append({'result': reply['probe_result'], 'completed': reply.get('movement_pulse_completed'),
                                  'callbacks': reply.get('movement_callbacks')})
        if not reply.get('movement_pulse_completed'):
            result['error'] = 'Pulso não confirmado; interrompendo.'
            break
    for _ in range(6):
        time.sleep(.25)
        with reader.process(2097152) as process:
            sample = observe_flight_state(process, reader.roots, with_position=True)
        sample['observed_monotonic'] = time.monotonic()
        result['samples'].append(sample)
    first = before['position']['position']
    last = result['samples'][-1]['position']['position']
    a, b = result['samples'][-2:]
    interval = b['observed_monotonic'] - a['observed_monotonic']
    result['horizontal_displacement'] = math.dist(first[:2], last[:2])
    result['vertical_displacement'] = last[2] - first[2]
    result['final_speed'] = math.dist(a['position']['position'], b['position']['position']) / interval
    result['stop_verified'] = result['final_speed'] < 1.0
    same_player = all(item['player_identity'] == before['player_identity'] and item['session'] == before['session']
                      for item in result['samples'])
    result['approved_in_game'] = bool(same_player and 'error' not in result and result['stop_verified']
                                      and result['horizontal_displacement'] > 1.0)
    result['ok'] = result['approved_in_game']
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--window', type=int, default=None)
    parser.add_argument('--angle', type=float, default=0.0, help='graus no plano XY (0 = +X)')
    parser.add_argument('--duration-ms', type=int, default=200)
    parser.add_argument('--pulses', type=int, default=1)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = {'execute_requested': args.execute, 'approved_in_game': False, 'ok': False}
    try:
        result = run(Path(__file__).resolve().parent, args.pid, args.window or find_window(args.pid),
                     angle_deg=args.angle, duration_ms=args.duration_ms, pulses=args.pulses, execute=args.execute)
    except (OSError, ValueError, RuntimeError) as exc:
        result.update(ok=False, error_type=type(exc).__name__, error=str(exc))
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf8')
    print(json.dumps({key: value for key, value in result.items() if key not in ('before', 'samples', 'validation')},
                     ensure_ascii=True))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
