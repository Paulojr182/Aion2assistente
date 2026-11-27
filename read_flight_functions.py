"""Read-only flight UFunction discovery in the local pawn's registered hierarchy.

Requires ordinary authorized process read access. Does not elevate, change game
protection, write memory, call a discovered function or approve a flight packet.
"""
import argparse
import json
from pathlib import Path
from aion.macro_reader import MacroReader
from aion.native_flight import discover




def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',type=int,required=True)
    parser.add_argument('--output',type=Path,default=Path('native_analysis/flight_functions_current.json'))
    args=parser.parse_args()
    try:
        reader=MacroReader(Path(__file__).resolve().parent,args.pid,None)
        with reader.process(67108864) as process:result=discover(process,reader.roots,include_movement=True)
        result['ok']=True;exit_code=0
    except (OSError,ValueError,RuntimeError) as exc:
        result={'ok':False,'error_type':type(exc).__name__,'error':str(exc),
                'game_actions_executed':False,'approved_in_game':False};exit_code=1
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps({key:value for key,value in result.items() if key!='functions'},ensure_ascii=True))
    return exit_code


if __name__=='__main__':raise SystemExit(main())
