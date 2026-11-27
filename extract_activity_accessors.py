"""Ground current table roots in verified call targets and getter operands."""
import json
from pathlib import Path
import sys
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE/'analysis_deps'))
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_MEM, X86_OP_REG, X86_REG_RIP, X86_REG_RBX, X86_REG_RAX


def main():
    evidence = json.loads((BASE/'native_analysis/activity_definition_probe.json').read_text('utf-8'))
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    md.detail = True
    result = {'session': evidence['session'], 'tables': {}}
    for name, accessor in evidence['activity_accessor_evidence'].items():
        raw = bytes.fromhex(accessor['code'])
        instructions = list(md.disasm(raw, accessor['rva']))
        roots = []
        for ins in instructions:
            ops = ins.operands
            if (ins.mnemonic == 'lea' and len(ops) == 2 and ops[0].type == X86_OP_REG
                    and ops[0].reg == X86_REG_RBX and ops[1].type == X86_OP_MEM
                    and ops[1].mem.base == X86_REG_RIP):
                roots.append(ins.address+ins.size+ops[1].mem.disp)
        if len(roots) != 1:
            raise ValueError('Table root unavailable or ambiguous')
        root = roots[0]
        rax = None
        vtables = []
        for ins in instructions:
            ops = ins.operands
            if ins.mnemonic == 'lea' and ops[0].type == X86_OP_REG and ops[0].reg == X86_REG_RAX:
                rax = (ins.address+ins.size+ops[1].mem.disp
                       if ops[1].type == X86_OP_MEM and ops[1].mem.base == X86_REG_RIP else None)
            elif (ins.mnemonic == 'mov' and len(ops) == 2 and ops[0].type == X86_OP_MEM
                  and ops[0].mem.base == X86_REG_RIP and ops[1].type == X86_OP_REG
                  and ops[1].reg == X86_REG_RAX and ins.address+ins.size+ops[0].mem.disp == root):
                if rax is not None:
                    vtables.append(rax)
        if not vtables or len(vtables) > 2:
            raise ValueError('Table constructor vtable unavailable or ambiguous')
        # The source getter inlines base construction before installing its
        # derived vtable. Keep both writes as evidence and check the final one.
        result['tables'][name] = {**accessor, 'root_rva': root, 'vtable_rva': vtables[-1],
                                 'constructor_vtable_writes': vtables}
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
