"""Extract interaction instruction patterns from the authenticated profile."""
import json
from pathlib import Path
import sys
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE/'analysis_deps'))
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_IMM, X86_OP_MEM, X86_REG_RIP


def make_templates(profile,selections):
    md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True
    result=[]
    for section,name in selections:
        rva,hexcode=profile[section]['anchors'][name]
        raw=bytes.fromhex(hexcode)
        instructions=list(md.disasm(raw,rva))
        if sum(i.size for i in instructions)!=len(raw):
            raise ValueError('Perfil de interação termina em instrução incompleta: '+name)
        operands=[]
        for ins in instructions:
            if ins.group(7) and ins.operands and ins.operands[0].type==X86_OP_IMM and ins.imm_size==4:
                operands.append((ins.address-rva+ins.imm_offset,ins.address-rva+ins.size))
            for op in ins.operands:
                if op.type==X86_OP_MEM and op.mem.base==X86_REG_RIP and ins.disp_size==4:
                    operands.append((ins.address-rva+ins.disp_offset,ins.address-rva+ins.size))
        result.append({'name':section+'.'+name,'old_rva':rva,'expected':raw.hex(),
            'operands':sorted(set(operands)),'radius':1048576})
    return result


def main():
    profile=json.loads((BASE/'native_analysis/reference_runtime_profile.json').read_text('utf-8'))
    result=make_templates(profile,(('environment','interaction_start'),('environment','action_lifecycle'),
                         ('controls','contextual_interaction_key'),('controls','contextual_action_resolver')))
    (BASE/'interaction_code_templates.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'templates':len(result),'bytes':sum(len(bytes.fromhex(r['expected'])) for r in result)}))


if __name__=='__main__':main()
