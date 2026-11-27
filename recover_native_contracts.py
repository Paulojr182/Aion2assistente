"""Read native constructor registrations and verified private constants only."""
from pathlib import Path
import json, sys, re

BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent/'hexpyrion-recovery/deps'))
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_MEM,X86_OP_REG,X86_OP_IMM,X86_REG_RIP

EVIDENCE=Path(r'C:\Users\Paulinho7\Documents\KingAion2_AtaqueAutomatico\RecuperacaoHEXPYRION')
TARGET=Path(r'C:\Users\Paulinho7\Documents\KingAion2_26262663_20261029_184240\Aion2Bot.exe')
pe=pefile.PE(str(TARGET));base=pe.OPTIONAL_HEADER.ImageBase
bounds={base+e.struct.BeginAddress:base+e.struct.EndAddress for e in pe.DIRECTORY_ENTRY_EXCEPTION}
mapping=json.loads((EVIDENCE/'grounded_entries.json').read_text(encoding='utf-8'))['mappings']
names=['steam_host.process_reader','steam_host.process_memory','steam_host.world_probe',
       'steam_host.retail_target_reader','steam_host.retail_player_identity',
       'steam_host.retail_discovery','steam_host.retail_character_frame',
       'steam_host.retail_character_query','steam_host.retail_combat',
       'steam_host.sdk_reflected_observation']
md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True
records=[]
def register(ins,operand):
    name=ins.reg_name(operand.reg)
    return 'r'+name[1:] if name.startswith('e') else name
for name in names:
    record=mapping[name];entry=record['entry'];end=bounds[entry]
    constants=json.loads((EVIDENCE/'constants_all'/(name+'.json')).read_text(encoding='utf-8'))
    table=record['constant_table']
    values={table+8*i:v for i,v in enumerate(constants)};state={}
    for ins in md.disasm(pe.get_data(entry-base,end-entry),entry):
        ops=ins.operands
        if ins.mnemonic in ('mov','lea') and len(ops)==2 and ops[0].type==X86_OP_REG:
            dest=register(ins,ops[0]);value=None
            if ops[1].type==X86_OP_MEM and ops[1].mem.base==X86_REG_RIP:
                address=ins.address+ins.size+ops[1].mem.disp
                value=('address' if ins.mnemonic=='lea' else 'constant',address)
            elif ops[1].type==X86_OP_REG:value=state.get(register(ins,ops[1]))
            elif ops[1].type==X86_OP_IMM:value=('address',ops[1].imm)
            state[dest]=value
        elif ins.mnemonic=='call':
            if ops[0].type==X86_OP_IMM and ops[0].imm==0x143bbb160:
                implementation=state.get('rcx');simple=state.get('rdx');qualified=state.get('r8')
                ptr=implementation[1] if implementation and implementation[0]=='address' else None
                simple=values.get(simple[1]) if simple and simple[0]=='constant' else None
                qualified=values.get(qualified[1]) if qualified and qualified[0]=='constant' else None
                qname=qualified if isinstance(qualified,str) else simple if isinstance(simple,str) else None
                if ptr in bounds and qname:
                    records.append({'module':name,'name':qname,'address':ptr,'end':bounds[ptr],
                                    'registration_call':ins.address})
            for reg in ('rax','rcx','rdx','r8','r9','r10','r11'):state[reg]=None
out=BASE/'native_analysis';out.mkdir(exist_ok=True)
(out/'registrations.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
selected=[r for r in records if r['module']=='steam_host.retail_target_reader' or
          r['name'] in ('read_player_identity','_WorldView.run_world','_WorldView.world_link')]
lines=[]
for r in selected:
    label=re.sub(r'[^A-Za-z0-9_]','_',r['module']+'_'+r['name'])
    lines.append(f"{label}\t{r['address']:x}\t{r['end']-1:x}")
(out/'targets.tsv').write_text('\n'.join(lines),encoding='utf-8')
print(json.dumps({'registrations':len(records),'selected_functions':len(selected),
                  'selected':[(r['module'],r['name']) for r in selected]}))
