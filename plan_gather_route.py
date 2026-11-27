"""Planejamento geométrico offline; não lê processo nem envia comandos ao jogo."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from aion.navigation3d import plan_gather_approach


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    identity,route=plan_gather_approach(json.loads(args.report.read_text('utf-8-sig')))
    result={'source_report':str(args.report),'source_is_saved_snapshot':True,
            'target_identity':identity,'geometry':asdict(route),
            'game_actions_executed':False,'approved_in_game':False,
            'inventory_observed':False,'item_receipt_confirmed':False}
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(result,ensure_ascii=True))
    return 0


if __name__=='__main__':raise SystemExit(main())
