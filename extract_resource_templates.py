"""Extract immutable instruction data; Capstone is analysis-only."""
import json,sys
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'hexpyrion-recovery/deps'))
from capstone import Cs,CS_ARCH_X86,CS_MODE_64
from capstone.x86 import X86_OP_IMM,X86_OP_MEM,X86_REG_RIP
source=Path(r'C:\Users\Paulinho7\Documents\KingAion2_AtaqueAutomatico\RecuperacaoHEXPYRION\constants_all\steam_host.retail_resource_profile.json')
values=json.loads(source.read_text('utf-8'));md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True
records=[]
for rva,name in ((145057392,'lookup'),(160368474,'actor_source'),(160368556,'health'),(160368691,'mana'),(160368924,'mana_max_conversion')):
    index=values.index(rva)
    encoded=next(value for value in values[index+1:] if isinstance(value,dict) and value.get('container')=='T')
    raw=bytes.fromhex(encoded['items'][0]);operands=[];calls=[]
    instructions=list(md.disasm(raw,rva))
    if sum(ins.size for ins in instructions)!=len(raw):raise ValueError('Incomplete disassembly')
    for ins in instructions:
        relative=ins.address-rva
        if ins.mnemonic=='call' and ins.operands[0].type==X86_OP_IMM:
            if ins.imm_size!=4:raise ValueError('Unsupported call')
            operands.append((relative+ins.imm_offset,relative+ins.size));calls.append(relative+ins.imm_offset)
        for operand in ins.operands:
            if operand.type==X86_OP_MEM and operand.mem.base==X86_REG_RIP:
                if ins.disp_size!=4:raise ValueError('Unsupported displacement')
                operands.append((relative+ins.disp_offset,relative+ins.size))
    record={'name':name,'old_rva':rva,'expected':raw.hex(),'operands':sorted(set(operands)),'calls':calls}
    if name=='actor_source':
        table_index=values.index(160368972)
        record['absolute_operands']=[[54,498]]
        record['jump_table_expected']=values[table_index+1]['items'][0]
    records.append(record)
(base/'resource_templates.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
print([(item['name'],item['old_rva']) for item in records])
