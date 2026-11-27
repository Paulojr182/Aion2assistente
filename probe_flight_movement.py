"""Validate, or explicitly send, one bounded upward 3D flight pulse."""
import argparse
import json
import math
from pathlib import Path
import time
from aion.macro_reader import MacroReader
from aion.native_flight import observe_flight_state
from aion.native_flight_packet import make_flight_movement_packet
from aion.background_probe import probe_thread


def run(base,pid,window,*,execute=False):
    reader=MacroReader(base,pid,window)
    snapshot=reader.snapshot()
    if (snapshot.player_health<=0 or snapshot.macro_active
            or snapshot.target is not None and snapshot.target.eligible and snapshot.target.health>0):
        raise ValueError('Personagem não está pronto para o teste de movimento.')
    bindings=reader.bindings('Action');profile=reader.movement_profile()
    artifact=reader.load('native/probe_build.json')['artifacts']['flight_movement']
    with reader.process(8388608) as process:
        before=observe_flight_state(process,reader.roots,with_position=True)
        if not before['position'].get('position_observed'):raise ValueError('Posição inicial indisponível.')
        packet=make_flight_movement_packet(bindings,profile,before,session=reader.session,
            direction=(0.,0.,1.),duration_ms=100,execute=execute)
        reply=probe_thread(process,window,base/'native'/artifact['filename'],artifact['sha256'],
            packet=packet,protocol='flight_movement')
    result={'before':before,'reply':reply,'samples':[],'game_actions_executed':reply['game_functions_called'],
            'approved_in_game':False,'pulse_timeout_completed':reply.get('movement_pulse_completed',False),
            'stop_verified':False}
    if not execute:
        result['ok']=reply.get('movement_validated',False)
        return result
    if reply['probe_result']!=0:result['ok']=False;return result
    for _ in range(8):
        time.sleep(.15)
        try:
            with reader.process(2097152) as process:sample=observe_flight_state(process,reader.roots,with_position=True)
            sample['observed_monotonic']=time.monotonic()
            if (sample['session']!=before['session'] or sample['player_identity']!=before['player_identity']
                    or sample['movement']['identity']!=before['movement']['identity']
                    or sample['movement']['MovementMode']!=5
                    or not sample['position'].get('position_observed')
                    or sample['position']['world']!=before['position']['world']):
                raise ValueError('Estado de voo/personagem/mundo mudou após o pulso.')
            result['samples'].append(sample)
        except (OSError,ValueError,RuntimeError) as exc:
            result['observation_error']=str(exc);break
    samples=result['samples']
    if len(samples)>=2:
        a,b=samples[-2:]
        delta=math.dist(a['position']['position'],b['position']['position'])
        interval=b['observed_monotonic']-a['observed_monotonic']
        result['last_speed_engine_units_per_second']=delta/interval if interval>0 else None
        result['stop_verified']=interval>0 and delta/interval<1.
        result['vertical_displacement']=samples[-1]['position']['position'][2]-before['position']['position'][2]
        result['approved_in_game']=bool(reply['movement_pulse_completed'] and result['vertical_displacement']>1
                                        and result['stop_verified'] and 'observation_error' not in result)
    result['ok']=result['approved_in_game']
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',type=int,required=True);parser.add_argument('--window',type=int,required=True)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    try:result=run(Path(__file__).resolve().parent,args.pid,args.window,execute=args.execute)
    except (OSError,ValueError,RuntimeError) as exc:
        result={'ok':False,'error':str(exc),'game_actions_executed':None if args.execute else False,'approved_in_game':False}
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1


if __name__=='__main__':raise SystemExit(main())
