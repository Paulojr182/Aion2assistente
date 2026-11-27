"""Validate a closed normal Move_Fly packet; --execute dispatches it once.

No movement-mode writes, cheat functions, desktop input or automatic retries.
An acknowledged callback is not a verified flight transition.
"""
import argparse
import json
from pathlib import Path
import time
from aion.macro_reader import MacroReader
from aion.action_bindings import observe_action_bindings
from aion.native_flight import observe_flight_state
from aion.native_flight_packet import make_flight_toggle_packet
from aion.background_probe import probe_thread


def run(base,pid,window,*,execute=False):
    reader=MacroReader(base,pid,window)
    snapshot=reader.snapshot()
    if (snapshot.player_health<=0 or snapshot.macro_active
            or snapshot.target is not None and snapshot.target.eligible and snapshot.target.health>0):
        raise ValueError('Personagem morto, macro ou alvo de combate ativo.')
    definitions=reader.load('internal_action_templates.json')
    with reader.process(8388608) as process:
        before=observe_flight_state(process,reader.roots)
        bindings=observe_action_bindings(process,reader.roots,definitions,action_name='Move_Fly')
        packet=make_flight_toggle_packet(bindings,before,session=reader.session,execute=execute)
        artifact=reader.load('native/probe_build.json')['artifacts']['flight_toggle']
        reply=probe_thread(process,window,base/'native'/artifact['filename'],artifact['sha256'],
                           packet=packet,protocol='flight')
    report={'before':before,'native_reply':reply,'execute_requested':execute,
            'game_actions_executed':reply['game_functions_called'],'samples':[],
            'flight_transition_verified':False,'approved_in_game':False}
    if reply['probe_result']!=0:return report
    if not execute:
        report['validation_without_action_passed']=reply['flight_binding_validated']
        return report
    deadline=time.monotonic()+2
    while time.monotonic()<deadline:
        try:
            with reader.process(2097152) as process:sample=observe_flight_state(process,reader.roots)
        except (OSError,ValueError,RuntimeError) as exc:
            report['observation_error']=str(exc)
            break
        sample['observed_monotonic']=time.monotonic()
        report['samples'].append(sample)
        if (sample['session']!=before['session'] or sample['player_identity']!=before['player_identity']
                or sample['movement']['identity']!=before['movement']['identity']):
            report['error']='Personagem/componente mudou após o envio.';break
        if sample['movement']['MovementMode']==5:
            report['flight_transition_verified']=reply['flight_action_dispatched']
            report['approved_in_game']=report['flight_transition_verified']
            report['approved_scope']='normal_move_fly_takeoff_only'
            break
        time.sleep(.1)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',type=int,required=True)
    parser.add_argument('--window',type=int,required=True)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();result={'execute_requested':args.execute,
        'game_actions_executed':None if args.execute else False,'approved_in_game':False}
    try:
        result=run(Path(__file__).resolve().parent,args.pid,args.window,execute=args.execute)
        result['ok']=bool(result.get('flight_transition_verified') if args.execute else result.get('validation_without_action_passed'))
    except (OSError,ValueError,RuntimeError) as exc:
        result.update(ok=False,error_type=type(exc).__name__,error=str(exc))
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1


if __name__=='__main__':raise SystemExit(main())
