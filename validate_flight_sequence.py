"""Explicit takeoff, dry 3D validation and one 100 ms vertical pulse; no retries."""
import argparse
import json
from pathlib import Path
from probe_native_flight import run as takeoff
from probe_flight_movement import run as movement


def run_sequence(base,pid,window):
    report={'stages':{},'approved_in_game':False,'scope':'takeoff_and_one_vertical_pulse'}
    try:
        report['stages']['takeoff']=takeoff(base,pid,window,execute=True)
        if not report['stages']['takeoff'].get('flight_transition_verified'):return report
        report['stages']['movement_validation']=movement(base,pid,window,execute=False)
        if not report['stages']['movement_validation'].get('ok'):return report
        report['stages']['movement_pulse']=movement(base,pid,window,execute=True)
        report['approved_in_game']=report['stages']['movement_pulse'].get('approved_in_game') is True
    except (OSError,ValueError,RuntimeError) as exc:
        report['error']=str(exc)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',type=int,required=True);parser.add_argument('--window',type=int,required=True)
    parser.add_argument('--execute',action='store_true',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    report=run_sequence(Path(__file__).resolve().parent,args.pid,args.window)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(report,ensure_ascii=True))
    return 0 if report['approved_in_game'] else 1


if __name__=='__main__':raise SystemExit(main())
