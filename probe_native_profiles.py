"""Compare original reviewed code fingerprints to the live game, read-only."""
from pathlib import Path
import argparse,json
from aion.native_memory import ReadOnlyProcess

parser=argparse.ArgumentParser()
parser.add_argument('--pid',type=int,required=True)
parser.add_argument('--image',required=True)
args=parser.parse_args()
profile=Path(__file__).resolve().parent/'native_profiles.json'
patterns={key:tuple((entry['rva'],bytes.fromhex(entry['expected'])) for entry in entries)
          for key,entries in json.loads(profile.read_text(encoding='utf-8')).items()}
report={'writes':False,'injection':False,'attacks':False,'capture':False,'categories':{}}
with ReadOnlyProcess(args.pid,args.image,max_bytes=2*1024*1024) as process:
    for category,entries in patterns.items():
        results=[]
        for rva,expected in entries:
            if type(rva) is not int or not isinstance(expected,bytes) or not expected:
                raise ValueError('Invalid profile fingerprint')
            if not 0 <= rva < process.image_size or len(expected)>process.image_size-rva:
                raise ValueError('Profile outside game image')
            try:
                actual=process.read(process.base+rva,len(expected))
                results.append({'rva':hex(rva),'size':len(expected),'matches':actual==expected})
            except OSError as exc:
                results.append({'rva':hex(rva),'matches':False,'error':str(exc)})
        report['categories'][category]=results
    report['bytes_read']=process.used
report['matched']=sum(r['matches'] for rs in report['categories'].values() for r in rs)
report['total']=sum(len(rs) for rs in report['categories'].values())
out=Path(__file__).resolve().parent/'native_analysis/live_profile_report.json'
out.write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in report.items() if k!='categories'}))
print(json.dumps({k:{'matched':sum(r['matches'] for r in rs),'total':len(rs)} for k,rs in report['categories'].items()}))
