"""One guarded collect action followed only by bounded animation diagnostics."""
import argparse
import json
from pathlib import Path
import time
import traceback
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.activity_adapter import LiveActivityDispatcher,build_gather_targets
from read_gather_hud_schema import run as inspect_hud


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',type=int,required=True);parser.add_argument('--window',type=int,required=True)
    parser.add_argument('--execute',action='store_true',required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();report={'game_actions_executed':False,'approved_in_game':False,'observations':[]}
    transport=None
    try:
        reader=MacroReader(Path(__file__).resolve().parent,args.pid,args.window)
        transport=MacroTransport(reader);snapshot=transport.snapshot()
        sources=reader.gather_sources()
        candidates=[t for t in build_gather_targets(sources['targets']) if t.valid and t.distance<=t.interaction_range]
        if not candidates:raise ValueError('Nenhum recurso elegível ao alcance.')
        target=min(candidates,key=lambda t:(t.distance,t.identity))
        sent=LiveActivityDispatcher(transport).gather(target.identity,session=snapshot.scope)
        report['game_actions_executed']=sent
        if not sent:raise ValueError('Despacho não confirmado; nenhuma repetição.')
        deadline=time.monotonic()+6
        while time.monotonic()<deadline:
            try:
                observation=inspect_hud(reader);report['observations'].append(observation)
                if any(a.get('players') for a in observation.get('sequence_arrays',())):break
            except (OSError,ValueError,RuntimeError) as exc:
                report['observations'].append({'error':str(exc),'traceback':traceback.format_exc()})
            time.sleep(.1)
    except (OSError,ValueError,RuntimeError) as exc:
        report['error']=str(exc);report['traceback']=traceback.format_exc()
    finally:
        if transport is not None:
            report['telemetry']=transport.telemetry()
            report['game_actions_executed']=report['telemetry'].get('collect_commands',0)>0
            transport.close()
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps({'game_actions_executed':report['game_actions_executed'],'observations':len(report['observations']),
        'error':report.get('error')},ensure_ascii=True))


if __name__=='__main__':main()
