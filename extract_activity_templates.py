"""Extract relocation-aware instruction evidence from original profile data."""
import argparse
import json
from pathlib import Path
import sys
from aion.constant_blob import ConstantBlob
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / 'analysis_deps'))
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_MEM, X86_OP_IMM, X86_REG_RIP


def pairs(value):
    if isinstance(value, dict):
        value = value.get('items', [])
    if not isinstance(value, list):
        return
    for index, current in enumerate(value):
        if type(current) is int and 0x4000000 <= current < 0x20000000 and index + 1 < len(value):
            following = value[index + 1]
            if following == 'fromhex' and index + 2 < len(value):
                following = value[index + 2]
            if isinstance(following, dict) and following.get('container') == 'T':
                following = following.get('items')
                following = following[0] if len(following) == 1 else None
            if isinstance(following, str):
                try:
                    raw = bytes.fromhex(following)
                except ValueError:
                    raw = b''
                if len(raw) >= 20:
                    yield current, raw
        if isinstance(current, (dict, list)):
            yield from pairs(current)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('modules', nargs='+')
    args = parser.parse_args()
    data = args.image.read_bytes()
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    md.detail = True
    result = []
    for module in args.modules:
        marker = b'.' + module.encode() + b'\0'
        offset = data.index(marker) + len(marker)
        size = int.from_bytes(data[offset:offset + 4], 'little')
        constants = ConstantBlob(data[offset + 4:offset + 4 + size]).decode()
        snippets = dict(pairs(constants))
        for rva in sorted(snippets):
            raw = snippets[rva]
            # Code profiles may split one instruction across contiguous chunks.
            if any(start < rva < start + len(value) for start, value in snippets.items()):
                continue
            while rva + len(raw) in snippets:
                raw += snippets[rva + len(raw)]
            instructions = list(md.disasm(raw, rva))
            if sum(ins.size for ins in instructions) != len(raw):
                continue
            operands = []
            for ins in instructions:
                if ins.group(7) and ins.operands and ins.operands[0].type == X86_OP_IMM and ins.imm_size == 4:
                    operands.append((ins.address-rva+ins.imm_offset, ins.address-rva+ins.size))
                for op in ins.operands:
                    if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP and ins.disp_size == 4:
                        operands.append((ins.address-rva+ins.disp_offset, ins.address-rva+ins.size))
            result.append({'name': module + ':' + hex(rva), 'old_rva': rva,
                           'expected': raw.hex(), 'operands': sorted(set(operands)),
                           'radius': 1048576})
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
