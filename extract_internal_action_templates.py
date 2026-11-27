"""Extract reviewed internal-action callback fingerprints without execution."""
import json,sys
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'hexpyrion-recovery/deps'))
from capstone import Cs,CS_ARCH_X86,CS_MODE_64
from capstone.x86 import X86_OP_IMM,X86_OP_MEM,X86_REG_RIP
path=Path(r'C:\Users\Paulinho7\Documents\KingAion2_AtaqueAutomatico\RecuperacaoHEXPYRION\constants_all\steam_host.internal_action_profile.json')
values=json.loads(path.read_text('utf-8'));records=[];md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True
for name,rva,encoded in (('boolean_method',values[3],values[8]),('boolean_delegate',values[5],values[9])):
    raw=bytes.fromhex(encoded['items'][0]);operands=[];references=[]
    instructions=list(md.disasm(raw,rva))
    if sum(ins.size for ins in instructions)!=len(raw):raise ValueError('Incomplete disassembly')
    for ins in instructions:
        offset=ins.address-rva
        if ins.mnemonic=='call' and ins.operands[0].type==X86_OP_IMM:
            if ins.imm_size!=4:raise ValueError('Unsupported call')
            operands.append((offset+ins.imm_offset,offset+ins.size))
        for operand in ins.operands:
            if operand.type==X86_OP_MEM and operand.mem.base==X86_REG_RIP:
                if ins.disp_size!=4:raise ValueError('Unsupported RIP operand')
                pair=(offset+ins.disp_offset,offset+ins.size);operands.append(pair);references.append(pair)
    records.append({'name':name,'old_rva':rva,'expected':raw.hex(),'operands':sorted(set(operands)),
                    'registry_references':references,'private_operands':[],'absolute_table_operands':[],'calls':[]})
(base/'internal_action_templates.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
print([{'name':item['name'],'bytes':len(bytes.fromhex(item['expected'])),'registry_references':item['registry_references']} for item in records])
