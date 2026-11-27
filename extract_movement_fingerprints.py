"""Generate exact current-build movement fingerprints from read-only evidence."""
import json
from pathlib import Path
import sys
BASE = Path(__file__).resolve().parent
sys.path.insert(0,str(BASE/'analysis_deps'))
from capstone import Cs,CS_ARCH_X86,CS_MODE_64


def main():
    evidence=json.loads((BASE/'native_analysis/movement_virtual_live.json').read_text('utf-8'))
    function=next(f for f in evidence['movement_functions'] if f['owner']=='Pawn' and f['name']=='AddMovementInput')
    body=evidence['movement_virtual']
    md=Cs(CS_ARCH_X86,CS_MODE_64)
    arrays=[]
    for label,value in (('movement_thunk',function['native_candidates']['216']),('movement_body',body)):
        raw=bytes.fromhex(value['code'])
        instructions=[]
        for ins in md.disasm(raw,value['rva']):
            instructions.append(ins)
            if ins.mnemonic=='ret':
                break
        if not instructions or instructions[-1].mnemonic!='ret':
            raise ValueError('Complete movement function not found')
        size=instructions[-1].address+instructions[-1].size-value['rva']
        raw=raw[:size]
        if label=='movement_thunk' and not any(i.mnemonic=='call' and i.op_str=='qword ptr [rax + 0x860]' for i in instructions):
            raise ValueError('Movement thunk virtual slot changed')
        arrays.append('inline constexpr std::uint8_t '+label+'_bytes[] = {'+','.join(f'0x{b:02x}' for b in raw)+'};')
    print('// Generated from current reflected Pawn.AddMovementInput and its virtual body.\n#pragma once\n#include <cstdint>\n'+'\n'.join(arrays))


if __name__=='__main__':main()
