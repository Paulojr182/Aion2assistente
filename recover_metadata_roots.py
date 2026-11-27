"""Read-only bounded metadata anchor recovery against the actual game client."""
import argparse,json
from pathlib import Path
from aion.native_memory import ReadOnlyProcess
from aion.metadata_templates import InstructionTemplate,recover_templates,MetadataRecoveryError
from aion.name_pool import inspect_metadata,NamePoolError

parser=argparse.ArgumentParser()
parser.add_argument('--pid',type=int,required=True)
parser.add_argument('--image',required=True)
args=parser.parse_args();base=Path(__file__).resolve().parent
definitions=json.loads((base/'metadata_templates.json').read_text(encoding='utf-8'))
templates=tuple(InstructionTemplate(v['name'],v['old_rva'],bytes.fromhex(v['expected']),
                                  tuple(tuple(p) for p in v['operands']),v['radius']) for v in definitions)
report={'writes':False,'injection':False,'attacks':False,'capture':False,'candidate_recovered':False}
try:
    with ReadOnlyProcess(args.pid,args.image,max_bytes=2097152+8192) as process:
        try:
            result=recover_templates(lambda rva,size:process.read(process.base+rva,size),process.image_size,templates)
            report.update(result);report['candidate_recovered']=True
        except MetadataRecoveryError as exc:
            report['error']=str(exc)
            if exc.partial:report['partial_evidence']=exc.partial
        roots=(report.get('roots') or report.get('partial_evidence',{}).get('independent_read_roots')
               or report.get('partial_evidence',{}).get('diagnostic_read_roots'))
        if roots:
            try:report['metadata_observation']=inspect_metadata(process,roots)
            except (OSError,NamePoolError) as exc:
                report['metadata_read_error']=str(exc)
                if isinstance(exc,NamePoolError) and exc.details:
                    report['metadata_diagnostics']=exc.details
except (OSError,MetadataRecoveryError) as exc:
    report['error']=str(exc)
    if isinstance(exc,MetadataRecoveryError) and exc.partial:
        report['partial_evidence']=exc.partial
(base/'native_analysis/metadata_candidate.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
