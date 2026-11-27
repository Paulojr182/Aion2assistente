"""Leitura somente leitura apenas do que a coleta usa: recursos na cena, interação e prompt contextual.
Nenhuma ação é enviada ao jogo."""
import argparse
import json
from dataclasses import asdict,is_dataclass
from pathlib import Path
from aion.macro_reader import MacroReader


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--output', default='native_analysis/read_gather_current.json')
    args = parser.parse_args()
    reader = MacroReader(Path(__file__).resolve().parent, args.pid, None)
    result = {'game_actions_executed': False}
    for name in ('gather_sources', 'movement_profile', 'interactions', 'contextual', 'gather_progress'):
        try:
            value = getattr(reader, name)()
            result[name] = asdict(value) if is_dataclass(value) else value
        except Exception as exc:
            result[name] = {'ok': False, 'error_type': type(exc).__name__, 'error': str(exc),
                            'details':getattr(exc,'details',{})}
            details=result[name]['details']
            if name=='contextual' and details.get('property')=='ActiveWidgetIndex':
                from aion.flight_analysis import inspect_flight_entry
                try:
                    with reader.process() as process:
                        captures=[]
                        for slot in details.get('property_accessor_slots',()):
                            if 'rva' not in slot:continue
                            rva=slot['rva'];code=process.read(process.base+rva,128)
                            entry={'rva':rva,'code':code.hex(),'calls':[]}
                            for call in inspect_flight_entry(code,rva,process.image_size)['direct_calls']:
                                target=call['target_rva']
                                if 0<=target<=process.image_size-128:
                                    body=process.read(process.base+target,128)
                                    entry['calls'].append({'rva':target,'code':body.hex()})
                            captures.append(entry)
                        details['accessor_static_captures']=captures
                except (OSError,ValueError,RuntimeError) as diagnostic_error:
                    details['accessor_capture_error']=str(diagnostic_error)
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), 'utf-8')
    for name, value in result.items():
        if isinstance(value, dict):
            print(name, '->', value.get('error_type') or value.get('stage') or 'ok', (value.get('error') or '')[:120])


if __name__ == '__main__':
    main()
