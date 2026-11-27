"""Read-only normal movement binding/code discovery; never invokes handlers."""
import argparse
import json
from pathlib import Path
from aion.macro_reader import MacroReader
from aion.action_bindings import observe_action_bindings,AXIS_DIAGNOSTIC_NAMES


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',type=int,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();result={'game_actions_executed':False,'dispatch_approved':False,'actions':{}}
    try:
        reader=MacroReader(Path(__file__).resolve().parent,args.pid,None)
        definitions=reader.load('internal_action_templates.json')
        for name in AXIS_DIAGNOSTIC_NAMES:
            with reader.process(8388608) as process:
                result['actions'][name]=observe_action_bindings(process,reader.roots,definitions,
                    action_name=name,diagnostic_only=True)
    except (OSError,ValueError,RuntimeError) as exc:result['error']=str(exc)
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps({'actions':list(result['actions']),'error':result.get('error')},ensure_ascii=True))


if __name__=='__main__':main()
