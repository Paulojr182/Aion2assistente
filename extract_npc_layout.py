"""Extract native NPC cache instruction/operand data from original constants."""
import json,sys
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'hexpyrion-recovery/deps'))
from capstone import Cs,CS_ARCH_X86,CS_MODE_64
from capstone.x86 import X86_OP_IMM,X86_OP_MEM,X86_REG_RIP
path=Path(r'C:\Users\Paulinho7\Documents\KingAion2_AtaqueAutomatico\RecuperacaoHEXPYRION\constants_all\steam_host.retail_npc_profile.json')
values=json.loads(path.read_text('utf-8'));rva=154203232;index=values.index(rva)
raw=bytes.fromhex(values[index+1]['items'][0]);md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True
operands=[];fields={'info':[],'cache':[],'cache_control':[]};roles={9944:'info',10224:'cache',10232:'cache_control'}
instructions=list(md.disasm(raw,rva))
if sum(ins.size for ins in instructions)!=len(raw):raise ValueError('Incomplete disassembly')
for ins in instructions:
    relative=ins.address-rva
    if ins.mnemonic=='call' and ins.operands[0].type==X86_OP_IMM:
        if ins.imm_size!=4:raise ValueError('Unsupported call')
        operands.append((relative+ins.imm_offset,relative+ins.size))
    for operand in ins.operands:
        if operand.type!=X86_OP_MEM:continue
        if operand.mem.base==X86_REG_RIP:
            if ins.disp_size!=4:raise ValueError('Unsupported RIP operand')
            operands.append((relative+ins.disp_offset,relative+ins.size))
        elif operand.mem.disp in roles and ins.disp_size==4:
            fields[roles[operand.mem.disp]].append(relative+ins.disp_offset)
result={'name':'npc_cache','old_rva':rva,'expected':raw.hex(),'operands':sorted(set(operands)),'fields':fields}
if not all(fields.values()):raise ValueError('Missing NPC operand role')
(base/'npc_layout.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print({key:len(value) for key,value in fields.items()})
