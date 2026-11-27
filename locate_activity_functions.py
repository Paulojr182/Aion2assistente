"""Locate module-name references in original code; emit bounded disassembly."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path
import re
import sys
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / 'analysis_deps'))
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_64


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('names', nargs='+')
    args = parser.parse_args()
    raw = args.image.read_bytes()
    pe = pefile.PE(data=raw)
    base = pe.OPTIONAL_HEADER.ImageBase
    bounds = sorted((e.struct.BeginAddress, e.struct.EndAddress) for e in pe.DIRECTORY_ENTRY_EXCEPTION)
    starts = [a for a, b in bounds]
    targets = {}
    for name in args.names:
        for match in re.finditer(re.escape(name.encode() + b'\0'), raw):
            rva = pe.get_rva_from_offset(match.start())
            targets[rva] = name
    text = next(s for s in pe.sections if s.Name.startswith(b'.text'))
    refs = []
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    for match in re.finditer(rb'[\x48\x4c]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]....', text.get_data(), re.S):
        rva = text.VirtualAddress + match.start()
        target = rva + 7 + int.from_bytes(match.group()[-4:], 'little', signed=True)
        if target not in targets:
            continue
        i = bisect_right(starts, rva) - 1
        if i < 0 or rva >= bounds[i][1]:
            continue
        start, end = bounds[i]
        lines = [f'{a-base:08x} {m} {o}' for a, size, m, o in
                 md.disasm_lite(pe.get_data(start, min(end - start, 200000)), base + start)]
        refs.append({'module': targets[target], 'name_rva': target, 'xref_rva': rva,
                     'function_rva': start, 'end_rva': end, 'disassembly': lines})
    print(json.dumps({'name_locations': targets, 'references': refs}, indent=2))


if __name__ == '__main__':
    main()
