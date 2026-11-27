"""Non-elevated client for a fixed current-user read-only diagnostic channel."""
import argparse,json,uuid
from pathlib import Path
from aion.local_pipe import PipeAPI
from aion.reader_protocol import TASKS
from aion.activity_readback import ACTIVITY_READ_TASKS

parser=argparse.ArgumentParser()
parser.add_argument('--pipe-name',required=True)
parser.add_argument('--task',choices=sorted(TASKS),required=True)
parser.add_argument('--output')
args=parser.parse_args();api=PipeAPI();handle=api.connect_client(args.pipe_name)
try:
    request={'id':uuid.uuid4().hex,'task':args.task}
    api.send(handle,json.dumps(request).encode('utf-8'))
    response=json.loads(api.receive(handle,65536,timeout=45 if args.task in ACTIVITY_READ_TASKS or args.task in ('metadata_wide','scene','positions','resource_layout','resources','npc_schema','npcs','target','combat_schema','input_schema','macro_schema','macro_snapshot','macro_compare','action_bindings') else 10).decode('utf-8'))
    if response.get('id')!=request['id']:raise RuntimeError('Resposta de outra solicitação.')
    api.send(handle,b'ACK')
finally:api.k.CloseHandle(handle)
if args.output:Path(args.output).write_text(json.dumps(response,indent=2),encoding='utf-8')
print(json.dumps(response,ensure_ascii=True))
