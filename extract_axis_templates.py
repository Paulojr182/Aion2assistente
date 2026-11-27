"""Add axis handler/delegate fingerprints from the authorized read-only captures; never executes code.

Inputs: native_analysis/axis_handler_code.json (method region) and
native_analysis/movement_axis_bindings_current.json (delegate thunk bytes).
Updates internal_action_templates.json idempotently (axis_method, axis_delegate).
"""
import json
import sys
from pathlib import Path

base = Path(__file__).resolve().parent
sys.path.insert(0, str(base / 'analysis_deps'))
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_IMM, X86_OP_MEM, X86_REG_RIP

METHOD_RVA, METHOD_LENGTH = 0x8F14E20, 0x4C0
DELEGATE_RVA, DELEGATE_LENGTH = 0x8F3D090, 0x88


def record(name, rva, raw):
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    md.detail = True
    instructions = list(md.disasm(raw, rva))
    if sum(item.size for item in instructions) != len(raw) or instructions[-1].mnemonic != 'ret':
        raise ValueError('Desmontagem incompleta ou sem retorno final: ' + name)
    operands, references = [], []
    for ins in instructions:
        offset = ins.address - rva
        if ins.mnemonic == 'call' and ins.operands[0].type == X86_OP_IMM:
            if ins.imm_size != 4:
                raise ValueError('Chamada nao suportada')
            operands.append((offset + ins.imm_offset, offset + ins.size))
        for operand in ins.operands:
            if operand.type == X86_OP_MEM and operand.mem.base == X86_REG_RIP:
                if ins.disp_size != 4:
                    raise ValueError('Operando RIP nao suportado')
                pair = (offset + ins.disp_offset, offset + ins.size)
                operands.append(pair)
                references.append(pair)
    return {'name': name, 'old_rva': rva, 'expected': raw.hex(), 'operands': sorted(set(operands)),
            'registry_references': references, 'private_operands': [], 'absolute_table_operands': [], 'calls': []}


def main():
    code = json.loads((base / 'native_analysis/axis_handler_code.json').read_text('utf-8'))
    region = code['regions']['axis_method']
    if region['rva'] != METHOD_RVA:
        raise ValueError('RVA do metodo divergente')
    method = bytes.fromhex(region['bytes'])[:METHOD_LENGTH]
    bindings = json.loads((base / 'native_analysis/movement_axis_bindings_current.json').read_text('utf-8'))
    item = bindings['actions']['Move_Forward']['bindings'][0]
    if item['method_rva'] != METHOD_RVA or item['callback_rva'] != DELEGATE_RVA:
        raise ValueError('Captura de bindings nao coincide com os RVAs revisados')
    delegate = bytes.fromhex(item['callback_bytes'])[:DELEGATE_LENGTH]
    if len(method) != METHOD_LENGTH or len(delegate) != DELEGATE_LENGTH:
        raise ValueError('Captura incompleta')
    path = base / 'internal_action_templates.json'
    records = [entry for entry in json.loads(path.read_text('utf-8')) if not entry['name'].startswith('axis_')]
    records.append(record('axis_method', METHOD_RVA, method))
    records.append(record('axis_delegate', DELEGATE_RVA, delegate))
    path.write_text(json.dumps(records, indent=2), encoding='utf-8')
    print({'records': [(entry['name'], len(entry['expected']) // 2, entry['registry_references'])
                       for entry in records if entry['name'].startswith('axis_')]})


if __name__ == '__main__':
    main()
