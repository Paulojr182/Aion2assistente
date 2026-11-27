"""Explicit bounded live test: approach one source, gather, confirm HUD and stop."""
import argparse
import json
import math
from pathlib import Path
import time
import traceback
from aion.activities import ActivityPolicy
from aion.activity_adapter import ActivityAdapter,LiveActivityObserver,LiveActivityDispatcher
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport


def run(base,pid,window,*,flight=True,seconds=45):
    reader=MacroReader(base,pid,window);transport=MacroTransport(reader)
    policy=ActivityPolicy('gathering');policy.start()
    observer=LiveActivityObserver(reader,confirmation='hud',flight_enabled=flight)
    adapter=None;deadline=time.monotonic()+seconds
    def cancelled():return time.monotonic()>=deadline or bool(adapter and adapter.completed_gathers)
    dispatcher=LiveActivityDispatcher(transport,flight_enabled=flight,cancelled=cancelled,chain_pulses=2,duration_ms=200)
    adapter=ActivityAdapter(policy,observer,dispatcher,confirmation='hud',clock=time.monotonic,cancelled=cancelled)
    result={'approved_in_game':False,'confirmation':'hud_only','item_receipt_confirmed':False,
            'events':[],'completed_gathers':{},'stop_verified':False,'game_actions_executed':None}
    last_message=None
    try:
        while time.monotonic()<deadline and policy.running and not adapter.completed_gathers:
            command=adapter.tick(time.monotonic())
            if command is not None or policy.status!=last_message:
                result['events'].append({'observed_monotonic':time.monotonic(),'status':policy.status,
                    'command':{'operation':command.operation,'argument':command.argument} if command else None})
                last_message=policy.status
            time.sleep(.12)
        result['completed_gathers']=dict(adapter.completed_gathers)
        result['last_collection_result']=adapter.last_collection_result
        result['final_status']=policy.status
        policy.stop()
        transport.stop_macro(force=True)
        before=reader.flight_state();time.sleep(.3);after=reader.flight_state()
        if (before['session']==after['session'] and before['player_identity']==after['player_identity']
                and before['position'].get('position_observed') and after['position'].get('position_observed')
                and before['position']['world']==after['position']['world']):
            result['stop_displacement']=math.dist(before['position']['position'],after['position']['position'])
            result['stop_verified']=result['stop_displacement']<1.
        result['final_state']=after
        result['approved_in_game']=bool(sum(adapter.completed_gathers.values())==1
            and adapter.last_collection_result=='hud_success' and result['stop_verified'])
    except (OSError,ValueError,RuntimeError) as exc:
        result['error_type']=type(exc).__name__;result['error']=str(exc)
        result['error_details']=getattr(exc,'details',{})
        result['observation_traceback']=traceback.format_exc()
        result['completed_gathers']=dict(adapter.completed_gathers)
        result['last_collection_result']=adapter.last_collection_result
    finally:
        policy.stop()
        try:transport.close()
        except (OSError,RuntimeError) as exc:result['cleanup_error']=str(exc);result['approved_in_game']=False
        result['telemetry']=transport.telemetry()
        result['game_actions_executed']=any(result['telemetry'].get(k,0)>0 for k in ('movement_pulses','collect_commands','flight_callback_calls'))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',type=int,required=True);parser.add_argument('--window',type=int,default=None)
    parser.add_argument('--ground-only',action='store_true',help='sem decolagem/voo: só caminhada terrestre')
    parser.add_argument('--seconds',type=int,default=45)
    parser.add_argument('--execute',action='store_true',required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    try:
        from probe_axis_pulse import find_window
        result=run(Path(__file__).resolve().parent,args.pid,args.window or find_window(args.pid),flight=not args.ground_only,seconds=min(max(args.seconds,10),120))
    except (OSError,ValueError,RuntimeError) as exc:
        result={'approved_in_game':False,'error':str(exc),'game_actions_executed':None}
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['approved_in_game'] else 1


if __name__=='__main__':raise SystemExit(main())
