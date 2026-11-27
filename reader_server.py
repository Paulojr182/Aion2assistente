"""One approved elevated read-only process; fixed local requests, lifetime 30 min."""
import argparse,json,os,threading
from pathlib import Path
from aion.local_pipe import PipeAPI
from aion.reader_protocol import parse_request
from aion.native_memory import ReadOnlyProcess
from aion.metadata_templates import InstructionTemplate,recover_templates,MetadataRecoveryError
from aion.name_pool import inspect_metadata
from aion.native_player import observe_player
from aion.native_metadata import recover_observation
from aion.native_scene import observe_scene
from aion.native_positions import observe_positions
from aion.resource_layout import recover_resource_layout
from aion.native_resources import observe_resources
from aion.native_npc_schema import observe_npc_schema
from aion.native_target import observe_target
from aion.target_code import recover_visibility
from aion.npc_layout import recover_npc_layout
from aion.native_npc import observe_npcs
from aion.combat_schema import observe_combat_schema
from aion.input_schema import observe_input_schema
from aion.macro_schema import observe_macro_schema
from aion.macro_probe import capture_macro_snapshot,snapshot_summary,compare_macro_snapshots
from aion.action_bindings import observe_action_bindings
from aion.activity_readback import ActivityReadback, ACTIVITY_READ_TASKS, observe_odyle_bounded

parser=argparse.ArgumentParser()
parser.add_argument('--pid',type=int,required=True);parser.add_argument('--image',required=True)
parser.add_argument('--pipe-name',required=True)
args=parser.parse_args();base=Path(__file__).resolve().parent
activity_readback=ActivityReadback(base)
definitions=json.loads((base/'metadata_templates.json').read_text(encoding='utf-8'))
templates=tuple(InstructionTemplate(v['name'],v['old_rva'],bytes.fromhex(v['expected']),
    tuple(tuple(p) for p in v['operands']),v['radius']) for v in definitions)
timer=threading.Timer(1800,lambda:os._exit(0));timer.daemon=True;timer.start()
api=PipeAPI();channel=api.server(args.pipe_name);roots=None;resource_layout=None;visibility_layout=None;npc_layout=None;macro_snapshot=None;requests=0;odyle_bytes=0
try:
    with ReadOnlyProcess(args.pid,args.image,max_bytes=134217728) as process:
        def metadata(wide=False):
            global roots
            found,result=recover_observation(process,templates,wide=wide)
            roots=found
            return result
        stopping=False
        while requests<64 and not stopping:
            if not api.accept(channel):continue
            request=None
            try:
                request=parse_request(api.receive(channel,2048));requests+=1
                task=request['task']
                if task=='status':
                    data={'reader_pid':os.getpid(),'game_pid':process.pid,'session':process.session,
                          'bytes_read':process.used + odyle_bytes,'image_size':process.image_size,
                          'roots_available':roots is not None,'attacks':False,'odyle_budget_per_request':True,
                          'visual_resource_selection':True,'visual_prompt_keys':True}
                elif task=='metadata':data=metadata()
                elif task=='metadata_wide':data=metadata(wide=True)
                elif task in ('gather_odyle', 'contextual'):
                    if roots is None:metadata(wide=True)
                    if roots is None:raise MetadataRecoveryError('Raizes de leitura nao validadas.')
                    data, used = observe_odyle_bounded(activity_readback, process, args.image, roots, task=task)
                    odyle_bytes += used
                elif task in ACTIVITY_READ_TASKS:
                    if roots is None:metadata(wide=True)
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    data=activity_readback.observe(process,roots,task)
                elif task=='resource_layout':
                    resource_definitions=json.loads((base/'resource_templates.json').read_text(encoding='utf-8'))
                    data=recover_resource_layout(process,resource_definitions)
                    resource_layout=data if data['read_layout_validated'] else None
                elif task=='resources':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    if resource_layout is None:raise MetadataRecoveryError('O layout de recursos ainda não foi validado.')
                    data=observe_resources(process,roots,resource_layout,resource_definitions)
                elif task=='npc_schema':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    data=observe_npc_schema(process,roots,json.loads((base/'npc_schema.json').read_text(encoding='utf-8')))
                elif task=='target':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    if resource_layout is None:
                        resource_definitions=json.loads((base/'resource_templates.json').read_text(encoding='utf-8'))
                        found=recover_resource_layout(process,resource_definitions)
                        if not found['read_layout_validated']:raise MetadataRecoveryError('Layout nativo de recursos não validado.')
                        resource_layout=found
                    target_definitions=json.loads((base/'target_templates.json').read_text(encoding='utf-8'))
                    if visibility_layout is None:visibility_layout=recover_visibility(process,target_definitions)
                    data=observe_target(process,roots,visibility_layout,target_definitions,resource_layout)
                elif task=='npcs':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    npc_definition=json.loads((base/'npc_layout.json').read_text(encoding='utf-8'))
                    if npc_layout is None:npc_layout=recover_npc_layout(process,npc_definition)
                    data=observe_npcs(process,roots,npc_layout,npc_definition,json.loads((base/'npc_schema.json').read_text(encoding='utf-8')))
                elif task=='combat_schema':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    data=observe_combat_schema(process,roots)
                elif task=='input_schema':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    data=observe_input_schema(process,roots)
                elif task=='macro_schema':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    data=observe_macro_schema(process,roots)
                elif task in ('macro_snapshot','macro_compare'):
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    current=capture_macro_snapshot(process,roots)
                    if task=='macro_snapshot':macro_snapshot=current;data=snapshot_summary(current)
                    else:
                        if macro_snapshot is None:raise MetadataRecoveryError('Snapshot de referência do macro ausente.')
                        data=compare_macro_snapshots(macro_snapshot,current)
                elif task=='action_bindings':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    data=observe_action_bindings(process,roots,json.loads((base/'internal_action_templates.json').read_text(encoding='utf-8')))
                elif task=='player':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    data=observe_player(process,roots)
                elif task=='scene':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    data=observe_scene(process,roots)
                elif task=='positions':
                    if roots is None:metadata()
                    if roots is None:raise MetadataRecoveryError('As raízes de leitura ainda não foram validadas.')
                    data=observe_positions(process,roots)
                else:data={'stopping':True};stopping=True
                response={'id':request['id'],'ok':True,'data':data}
            except (OSError,ValueError,RuntimeError) as exc:
                response={'id':request['id'] if request else None,'ok':False,
                          'error':str(exc),'error_type':type(exc).__name__,
                          'error_code':getattr(exc, 'winerror', None) or getattr(exc, 'errno', None)}
                if isinstance(getattr(exc,'details',None),dict):response['details']=exc.details
            try:
                payload=json.dumps(response,ensure_ascii=True).encode('utf-8')
                if len(payload)>65536:
                    payload=json.dumps({'id':request['id'] if request else None,'ok':False,
                        'error':'Relatório excedeu o limite do canal local.','error_type':'ResponseLimitExceeded'}).encode('utf-8')
                api.send(channel,payload)
                if api.receive(channel,16,timeout=2)!=b'ACK':
                    raise ValueError('Confirmação de resposta inválida.')
            except (OSError,ValueError):pass
            finally:api.k.DisconnectNamedPipe(channel)
finally:
    timer.cancel();api.k.CloseHandle(channel)
