"""Validate native Macro frames, or explicitly run one start/finish cycle."""
import argparse,json,time,ctypes as C,os,sys,uuid
from datetime import datetime,timezone
from pathlib import Path
from aion.native_memory import ReadOnlyProcess
from aion.metadata_templates import InstructionTemplate
from aion.native_metadata import recover_observation
from aion.action_bindings import observe_action_bindings
from aion.native_macro_cycle import make_macro_cycle_packet,make_next_target_packet,make_macro_lease_packet
from aion.background_probe import probe_thread

parser=argparse.ArgumentParser()
parser.add_argument('--pid',type=int,required=True);parser.add_argument('--window',type=int,required=True)
parser.add_argument('--output',required=True);parser.add_argument('--execute-cycle',action='store_true')
parser.add_argument('--wait-background',action='store_true')
parser.add_argument('--next-target',action='store_true')
parser.add_argument('--execute-next-target',action='store_true')
parser.add_argument('--execute-lease',action='store_true')
args=parser.parse_args();base=Path(__file__).resolve().parent
next_target=args.next_target or args.execute_next_target
if sum((bool(next_target),args.execute_cycle,args.execute_lease))>1:parser.error('Escolha apenas um tipo de ação.')
execute=args.execute_cycle or args.execute_next_target or args.execute_lease
image=Path(r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe')
output=Path(args.output)
run={'run_id':uuid.uuid4().hex,'started_at':datetime.now(timezone.utc).isoformat()}
def save_report(result):
    temporary=output.with_name(output.name+'.'+run['run_id']+'.tmp')
    try:
        temporary.write_text(json.dumps({**run,**result},indent=2),encoding='utf-8')
        os.replace(temporary,output)
    finally:
        temporary.unlink(missing_ok=True)
save_report({'status':'running','ok':None,'action_dispatch_state':'not_sent',
             'game_functions_called':False,'keyboard_or_mouse_events_sent':False})
probe_entered=False
result=None
try:
    if args.wait_background:
        user=C.WinDLL('user32',use_last_error=True);user.GetForegroundWindow.restype=C.c_void_p
        deadline=time.monotonic()+25
        while user.GetForegroundWindow()==args.window:
            if time.monotonic()>=deadline:raise RuntimeError('Teste não enviado: o jogo permaneceu em primeiro plano.')
            time.sleep(0.1)
    with ReadOnlyProcess(args.pid,str(image),max_bytes=67108864) as process:
        data=json.loads((base/'metadata_templates.json').read_text('utf-8'))
        templates=tuple(InstructionTemplate(item['name'],item['old_rva'],bytes.fromhex(item['expected']),
            tuple(tuple(pair) for pair in item['operands']),item['radius']) for item in data)
        roots,metadata=recover_observation(process,templates,wide=True)
        if roots is None:raise RuntimeError('Raízes atuais de leitura não validadas.')
        bindings=observe_action_bindings(process,roots,json.loads((base/'internal_action_templates.json').read_text('utf-8')),
                                         action_name='Combat_NextTarget' if next_target else 'Macro')
        factory=make_next_target_packet if next_target else (make_macro_lease_packet if args.execute_lease else make_macro_cycle_packet)
        packet=factory(bindings,session=process.session,execute=execute)
        manifest=json.loads((base/'native/probe_build.json').read_text('utf-8'))
        artifact=manifest['artifacts']['macro_cycle']
        target_before=None
        if args.execute_next_target:
            from aion.resource_layout import recover_resource_layout
            from aion.target_code import recover_visibility
            from aion.native_target import observe_target
            resource_layout=recover_resource_layout(process,json.loads((base/'resource_templates.json').read_text('utf-8')))
            if not resource_layout.get('read_layout_validated'):raise RuntimeError('Layout de recursos não validado para conferir o alvo.')
            target_definitions=json.loads((base/'target_templates.json').read_text('utf-8'))
            visibility_layout=recover_visibility(process,target_definitions)
            target_before=observe_target(process,roots,visibility_layout,target_definitions,resource_layout)
        probe_entered=True
        result=probe_thread(process,args.window,base/'native'/artifact['filename'],artifact['sha256'],packet=packet,protocol='macro_cycle',require_background=args.wait_background)
        mode=('next_target_once' if execute else 'next_target_validation') if next_target else ('controlled_cycle' if execute else 'validation_only')
        if args.execute_lease:mode='bounded_500ms_lease'
        result.update(ok=result['probe_result']==0,session=process.session,requested_mode=mode)
        if args.execute_next_target:
            time.sleep(0.25)
            target_after=observe_target(process,roots,visibility_layout,target_definitions,resource_layout)
            def identities(observation):
                return sorted((item['actor']['index'],item['actor']['serial']) for item in observation['targets']
                              if item.get('selection_current_verified') and 'actor' in item)
            result.update(selection_before=target_before,selection_after=target_after,
                          selection_after_verified=target_after['selection_current_verified'],
                          verified_selection_changed=identities(target_before)!=identities(target_after))
except (OSError,ValueError,RuntimeError) as exc:
    dispatch_evidence=result
    result={'ok':False,'error_type':type(exc).__name__,'error':str(exc),
        'game_functions_called':None if probe_entered and execute else False,
        'action_dispatch_state':'not_confirmed' if probe_entered else 'not_sent',
        'keyboard_or_mouse_events_sent':False,'background_commands_implemented':False}
    if dispatch_evidence is not None:
        result.update(native_dispatch=dispatch_evidence,
                      game_functions_called=dispatch_evidence['game_functions_called'],
                      action_dispatch_state='native_response_received_followup_failed')
result.update(status='finished',finished_at=datetime.now(timezone.utc).isoformat())
save_report(result)
print(json.dumps({**run,**result}))
sys.exit(0 if result['ok'] else 1)
