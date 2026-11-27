"""Separate, explicit game-thread validation. Does not dispatch game actions."""
import argparse,json
from pathlib import Path
from aion.native_memory import ReadOnlyProcess
from aion.background_probe import probe_thread

parser=argparse.ArgumentParser()
parser.add_argument('--pid',type=int,required=True);parser.add_argument('--window',type=int,required=True)
parser.add_argument('--output',required=True)
args=parser.parse_args();base=Path(__file__).resolve().parent
image=Path(r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe')
manifest=json.loads((base/'native/probe_build.json').read_text('utf-8'))
artifact=manifest['artifacts']['background_probe']
try:
    with ReadOnlyProcess(args.pid,str(image),max_bytes=65536) as process:
        result=probe_thread(process,args.window,base/'native'/artifact['filename'],artifact['sha256'])
        result.update(ok=True,session=process.session,target_scope='AION2_game_thread_validation_only')
except (OSError,ValueError,RuntimeError) as exc:
    result={'ok':False,'error_type':type(exc).__name__,'error':str(exc),'game_functions_called':False,
            'keyboard_or_mouse_events_sent':False,'background_commands_implemented':False}
Path(args.output).write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result))
