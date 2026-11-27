"""Read-only exact gather-code diagnosis with 4 KiB pages; no pattern changes."""
import argparse
import json
from pathlib import Path
from aion.macro_reader import MacroReader
from aion.code_anchors import recover_code_anchors
from aion.metadata_templates import InstructionTemplate,MetadataRecoveryError
from aion.native_gather_sources import REQUIRED_GATHER_SOURCE_ANCHORS


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',type=int,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();base=Path(__file__).resolve().parent
    result={'game_actions_executed':False,'pattern_changed':False,'records':[]}
    try:
        reader=MacroReader(base,args.pid,None)
        definitions=reader.load('activity_code_templates.json')
        previous=json.loads((base/'native_analysis/activity_code_live.json').read_text('utf8'))
        with reader.process(33554432) as process:
            result['session']=process.session
            for source in definitions:
                if source['name'] not in REQUIRED_GATHER_SOURCE_ANCHORS:continue
                template=InstructionTemplate(source['name'],source['old_rva'],bytes.fromhex(source['expected']),
                    tuple(tuple(v) for v in source['operands']),source['radius'])
                row={'name':source['name'],'page_size':4096,'old_rva':source['old_rva']}
                try:
                    anchors=recover_code_anchors(lambda rva,size:process.read(process.base+rva,size),
                        process.image_size,(template,),page_size=4096)
                    row.update(matched=True,rva=anchors[0][1],current=anchors[0][2].hex())
                except (OSError,MetadataRecoveryError) as exc:row.update(matched=False,error=str(exc))
                historical=[r for r in previous if r.get('name')==source['name'] and 'rva' in r]
                for r in historical[:1]:
                    try:row['historical_location_current_bytes']={'rva':r['rva'],
                        'current':process.read(process.base+r['rva'],len(template.expected)).hex()}
                    except OSError as exc:row['historical_location_error']=str(exc)
                    low=max(0,source['old_rva']-source['radius'])
                    chunk=low+((r['rva']-low)//4096)*4096
                    for label,address,size in (('scan_chunk',chunk,4096),
                        ('aligned_page',r['rva']//4096*4096,4096)):
                        try:
                            data=process.read(process.base+address,size)
                            row[label]={'rva':address,'bytes_read':len(data),
                                'matches':[address+m.start() for m in template.pattern().finditer(data)]}
                        except OSError as exc:row[label]={'rva':address,'error':str(exc)}
                result['records'].append(row)
    except (OSError,ValueError,RuntimeError) as exc:result['error']=str(exc)
    result['ok']=len(result['records'])==len(REQUIRED_GATHER_SOURCE_ANCHORS) and all(r['matched'] for r in result['records'])
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1


if __name__=='__main__':raise SystemExit(main())
