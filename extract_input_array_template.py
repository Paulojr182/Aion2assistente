"""Extract original reviewed FArrayProperty copy instructions as data."""
import json,sys
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'hexpyrion-recovery/deps'))
from capstone import Cs,CS_ARCH_X86,CS_MODE_64
from capstone.x86 import X86_OP_IMM,X86_OP_MEM,X86_REG_RIP
path=Path(r'C:\Users\Paulinho7\Documents\KingAion2_AtaqueAutomatico\RecuperacaoHEXPYRION\constants_all\steam_host.input_mapping_probe.json')
values=json.loads(path.read_text('utf-8'));raw=bytes.fromhex(values[166]['items'][0]);rva=values[163]
md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True;operands=[]
instructions=list(md.disasm(raw,rva))
if sum(ins.size for ins in instructions)!=len(raw):raise ValueError('Incomplete disassembly')
for ins in instructions:
    relative=ins.address-rva
    if ins.mnemonic=='call' and ins.operands[0].type==X86_OP_IMM:
        if ins.imm_size!=4:raise ValueError('Unsupported call')
        operands.append((relative+ins.imm_offset,relative+ins.size))
    for operand in ins.operands:
        if operand.type==X86_OP_MEM and operand.mem.base==X86_REG_RIP:
            if ins.disp_size!=4:raise ValueError('Unsupported RIP operand')
            operands.append((relative+ins.disp_offset,relative+ins.size))
result={'name':'input_array_copy','old_rva':rva,'expected':raw.hex(),'operands':sorted(set(operands)),
        'private_operands':[],'absolute_table_operands':[],'calls':[]}
(base/'input_array_template.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print({'reviewed_prefix_bytes':len(raw)})
