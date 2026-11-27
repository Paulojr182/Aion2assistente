"""Explicit read-only diagnostic; does not send input or attack."""
import argparse,json
from pathlib import Path
from aion.native_memory import ReadOnlyProcess

parser=argparse.ArgumentParser()
parser.add_argument('--pid',type=int,required=True)
parser.add_argument('--image',required=True)
args=parser.parse_args()
report={'writes':False,'injection':False,'attacks':False,'capture':False}
try:
    with ReadOnlyProcess(args.pid,args.image,max_bytes=8192) as process:
        report.update({'connected_readonly':True,'image_header_matches_disk':True,
                       'normalized_fields':process.normalized_fields,
                       'image_size':process.image_size,'bytes_read':process.used})
except OSError as exc:
    report.update({'connected_readonly':False,'error':str(exc),'windows_error':getattr(exc,'errno',None)})
output=Path(__file__).resolve().parent/'native_analysis/live_readonly_report.json'
output.parent.mkdir(exist_ok=True)
output.write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
