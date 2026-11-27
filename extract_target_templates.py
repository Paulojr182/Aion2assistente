"""Extract reviewed target/visibility instruction data, never execute it."""
import json,sys
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'hexpyrion-recovery/deps'))
from capstone import Cs,CS_ARCH_X86,CS_MODE_64
from capstone.x86 import X86_OP_IMM,X86_OP_MEM,X86_REG_RIP
path=Path(r'C:\Users\Paulinho7\Documents\KingAion2_AtaqueAutomatico\RecuperacaoHEXPYRION\constants_all\steam_host.retail_target_profile.json')
values=json.loads(path.read_text('utf-8'));md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True;records=[]
for rva,name in ((160361152,'tick'),(160361504,'wrapper'),(160366096,'source'),(100754736,'visible'),(100762784,'slate_reference')):
    index=values.index(rva)
    encoded=next(value for value in values[index+1:] if isinstance(value,dict) and value.get('container')=='T')
    raw=bytes.fromhex(encoded['items'][0]);operands=[];calls=[];private=[];absolute=[]
    instructions=list(md.disasm(raw,rva))
    if sum(ins.size for ins in instructions)!=len(raw):raise ValueError('Incomplete disassembly')
    for ins in instructions:
        relative=ins.address-rva
        if ins.mnemonic=='call' and ins.operands[0].type==X86_OP_IMM:
            if ins.imm_size!=4:raise ValueError('Unsupported call')
            pair=(relative+ins.imm_offset,relative+ins.size);operands.append(pair);calls.append((*pair,ins.operands[0].imm))
        for operand in ins.operands:
            if operand.type!=X86_OP_MEM:continue
            if operand.mem.base==X86_REG_RIP:
                if ins.disp_size!=4:raise ValueError('Unsupported RIP operand')
                operands.append((relative+ins.disp_offset,relative+ins.size))
            elif operand.mem.disp==9928 and ins.disp_size==4:
                private.append(relative+ins.disp_offset)
            elif operand.mem.disp==160368972 and ins.disp_size==4:
                absolute.append(relative+ins.disp_offset)
    records.append({'name':name,'old_rva':rva,'expected':raw.hex(),'operands':sorted(set(operands)),
                    'calls':calls,'private_operands':private,'absolute_table_operands':absolute})
(base/'target_templates.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
print([{'name':item['name'],'bytes':len(bytes.fromhex(item['expected'])),'private_fields':len(item['private_operands'])} for item in records])
