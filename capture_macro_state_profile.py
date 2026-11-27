"""Capture read guards for handlers reached by the observed native Macro route.

Never calls the game. A captured profile remains a code/layout observation,
not evidence that a macro has executed successfully.
"""
import argparse,json,sys
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent/'hexpyrion-recovery/deps'))
sys.path.insert(0,str(BASE/'analysis_deps'))
import capstone
from aion.native_memory import ReadOnlyProcess
from analyze_macro_dispatch import observe_input_maps

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--pid',type=int,required=True)
parser.add_argument('--image',required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
with ReadOnlyProcess(args.pid,args.image,max_bytes=67108864) as process:
    observation=observe_input_maps(process,controls=True)
    candidate=observation['active_candidate']
    if candidate is None or candidate['offset']!=1496:
        raise ValueError('Candidato de estado não possui o layout revisado.')
    methods={}
    for mapping in observation['maps']:
        for entry in mapping['entries']:
            bound=entry.get('bound_handler')
            if entry['key'][0]==199 and bound and bound['owner_is_current_input']:
                if entry['key'][1] in methods:raise ValueError('Handler duplicado.')
                methods[entry['key'][1]]=bound['method_rva']
    if set(methods)!={0,1} or methods[1]-methods[0]!=256:
        raise ValueError('Par de handlers de Macro não reconhecido.')
    decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);decoder.detail=True
    records=[]
    for key,name,size in ((0,'macro_start_state',256),(1,'macro_stop_state',80)):
        rva=methods[key];raw=process.read(process.base+rva,size);operands=[]
        for ins in decoder.disasm(raw,rva):
            if ins.group(capstone.CS_GRP_CALL) and ins.imm_size==4:
                operands.append([ins.address-rva+ins.imm_offset,ins.address-rva+ins.size])
            if ins.disp_size==4 and any(op.type==capstone.CS_OP_MEM and op.mem.base==capstone.x86.X86_REG_RIP for op in ins.operands):
                operands.append([ins.address-rva+ins.disp_offset,ins.address-rva+ins.size])
        records.append({'name':name,'old_rva':rva,'expected':raw.hex(),'operands':sorted(operands)})
    result={'schema':1,'build':26429009,'image_size':process.image_size,'session':process.session,
            'player_action_system_offset':64,'active_offset':1496,'control_id':199,
            'code_layout_observed':True,'behavior_verified':False,'templates':records}
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
