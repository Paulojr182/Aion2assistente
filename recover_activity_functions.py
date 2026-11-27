"""Recover callable registration identities and annotated native bodies.

Data-only analysis of PE code and decoded constants. Original gameplay and
licensing/checkpoint code are never executed or modified.
"""
import argparse
from bisect import bisect_right
import json
from pathlib import Path
import re
import sys
from aion.constant_blob import ConstantBlob
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / 'analysis_deps'))
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_MEM, X86_OP_IMM, X86_OP_REG, X86_REG_RIP


def normalized(name):
    aliases = {'eax': 'rax', 'ebx': 'rbx', 'ecx': 'rcx', 'edx': 'rdx',
               'esi': 'rsi', 'edi': 'rdi', 'ebp': 'rbp', 'esp': 'rsp'}
    return aliases.get(name, name[:-1] if re.fullmatch(r'r\d+[dwb]', name) else name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('modules', nargs='+')
    parser.add_argument('--bodies', action='store_true')
    parser.add_argument('--function', default='.*')
    args = parser.parse_args()
    raw = args.image.read_bytes()
    pe = pefile.PE(data=raw)
    base = pe.OPTIONAL_HEADER.ImageBase
    bounds = sorted((e.struct.BeginAddress, e.struct.EndAddress) for e in pe.DIRECTORY_ENTRY_EXCEPTION)
    starts = [a for a, b in bounds]
    ends = dict(bounds)
    text = next(s for s in pe.sections if s.Name.startswith(b'.text'))
    names = {}
    constants = {}
    for name in args.modules:
        marker = b'.' + name.encode() + b'\0'
        start = raw.index(marker) + len(marker)
        size = int.from_bytes(raw[start:start + 4], 'little')
        constants[name] = ConstantBlob(raw[start + 4:start + 4 + size]).decode()
        for match in re.finditer(re.escape(name.encode() + b'\0'), raw):
            names[base + pe.get_rva_from_offset(match.start())] = name
    constructors = {}
    for match in re.finditer(rb'[\x48\x4c]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]....', text.get_data(), re.S):
        rva = text.VirtualAddress + match.start()
        target = base + rva + 7 + int.from_bytes(match.group()[-4:], 'little', signed=True)
        if target in names:
            i = bisect_right(starts, rva) - 1
            if i >= 0 and rva < bounds[i][1]:
                constructors[(names[target], bounds[i][0])] = bounds[i][1]
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    md.detail = True
    output = {}
    for (name, entry), end in constructors.items():
        instructions = list(md.disasm(pe.get_data(entry, end - entry), base + entry))
        state, registrations, table = {}, [], None
        for ins in instructions:
            ops = ins.operands
            if ins.mnemonic in ('lea', 'mov') and len(ops) == 2 and ops[0].type == X86_OP_REG:
                value = None
                if ops[1].type == X86_OP_MEM and ops[1].mem.base == X86_REG_RIP:
                    address = ins.address + ins.size + ops[1].mem.disp
                    value = ('address' if ins.mnemonic == 'lea' else 'constant', address)
                elif ops[1].type == X86_OP_REG:
                    value = state.get(normalized(ins.reg_name(ops[1].reg)))
                elif ops[1].type == X86_OP_IMM:
                    value = ('address', ops[1].imm)
                state[normalized(ins.reg_name(ops[0].reg))] = value
            elif ins.mnemonic == 'xor' and len(ops) == 2 and ops[0].type == X86_OP_REG and ops[1].type == X86_OP_REG and ops[0].reg == ops[1].reg:
                state[normalized(ins.reg_name(ops[0].reg))] = ('address', 0)
            elif ins.mnemonic == 'call':
                target = ops[0].imm if ops and ops[0].type == X86_OP_IMM else None
                if target == base + 0x3c0a740 and state.get('r8', (None, None))[1] in names:
                    table = state.get('rdx', (None, None))[1]
                if target == base + 0x3bbb160:
                    registrations.append((ins.address, dict(state)))
                for reg in ('rax', 'rcx', 'rdx', 'r8', 'r9', 'r10', 'r11'):
                    state[reg] = None
        if table is None:
            continue
        values = {table + 8 * i: value for i, value in enumerate(constants[name])}
        functions = []
        for registration, state in registrations:
            implementation = state.get('rcx')
            if not implementation or implementation[0] != 'address':
                continue
            rva = implementation[1] - base
            if rva not in ends:
                continue
            simple, qualified = state.get('rdx'), state.get('r8')
            simple = values.get(simple[1]) if simple and simple[0] == 'constant' else None
            qualified = values.get(qualified[1]) if qualified and qualified[0] == 'constant' else None
            label = qualified if isinstance(qualified, str) else simple
            if not isinstance(label, str):
                continue
            if not re.search(args.function, label):
                continue
            function = {'name': label, 'rva': rva, 'end_rva': ends[rva],
                        'registration_rva': registration - base}
            if args.bodies:
                lines = []
                for ins in md.disasm(pe.get_data(rva, ends[rva] - rva), base + rva):
                    notes = []
                    for operand in ins.operands:
                        if operand.type == X86_OP_MEM and operand.mem.base == X86_REG_RIP:
                            value = values.get(ins.address + ins.size + operand.mem.disp)
                            if value is not None:
                                notes.append(json.dumps(value, ensure_ascii=True))
                    lines.append(f'{ins.address-base:08x} {ins.mnemonic} {ins.op_str}' + (' ; ' + ' | '.join(notes) if notes else ''))
                function['disassembly'] = lines
            functions.append(function)
        output[name] = {'initializer_rva': entry, 'constant_table_rva': table - base,
                        'constants': len(constants[name]), 'functions': functions}
    print(json.dumps(output, indent=2, ensure_ascii=True))


if __name__ == '__main__':
    main()
