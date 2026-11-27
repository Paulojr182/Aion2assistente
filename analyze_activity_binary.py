"""Static, read-only inventory of quest/gather/navigation binary evidence.

Does not import, launch, patch or load the inspected binaries. Identifier
matches are leads, not recovered source or proof of a working game command.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from bisect import bisect_right

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / 'analysis_deps'))
import pefile

TERMS = re.compile(r'quest|gather|collect|harvest|navigate|navigation|pathfind|interact|loot', re.I)
IDENTIFIER = re.compile(rb'[A-Za-z_][A-Za-z0-9_.:/-]{5,180}')


def inspect(path):
    data = path.read_bytes()
    pe = pefile.PE(data=data, fast_load=False)
    functions = sorted((entry.struct.BeginAddress, entry.struct.EndAddress)
                       for entry in getattr(pe, 'DIRECTORY_ENTRY_EXCEPTION', ()))
    sections = [{'name': section.Name.rstrip(b'\0').decode('ascii', 'replace'),
                 'rva': section.VirtualAddress, 'raw_offset': section.PointerToRawData,
                 'raw_size': section.SizeOfRawData}
                for section in pe.sections]
    strings = []
    seen = set()
    for match in IDENTIFIER.finditer(data):
        value = match.group().decode('ascii')
        # Restrict evidence to dotted names and symbolic identifiers. No account
        # data, dumps of runtime state, configuration values or arbitrary prose.
        if not TERMS.search(value) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*', value):
            continue
        if value in seen:
            continue
        seen.add(value)
        try:
            rva = pe.get_rva_from_offset(match.start())
        except pefile.PEFormatError:
            rva = None
        strings.append({'identifier': value, 'file_offset': match.start(), 'rva': rva})
    exports = [{'name': item.name.decode('ascii', 'replace') if item.name else None,
                'rva': item.address, 'ordinal': item.ordinal}
               for item in getattr(getattr(pe, 'DIRECTORY_ENTRY_EXPORT', None), 'symbols', ())]
    modules = []
    text_section = next(s for s in pe.sections if s.Name.startswith(b'.text'))
    code = text_section.get_data()
    references = {}
    starts = [start for start, end in functions]
    for instruction in re.finditer(rb'[\x48\x4c]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]....', code, re.S):
        instruction_rva = text_section.VirtualAddress + instruction.start()
        target_rva = instruction_rva + 7 + int.from_bytes(instruction.group()[-4:], 'little', signed=True)
        index = bisect_right(starts, instruction_rva) - 1
        if index >= 0 and instruction_rva < functions[index][1]:
            references.setdefault(target_rva, []).append({
                'instruction_rva': instruction_rva, 'function_rva': functions[index][0],
                'function_end_rva': functions[index][1]})
    # Nuitka module constant records: '.' + qualified name + NUL + uint32
    # payload size. Restrict to application namespaces and bounded records.
    for match in re.finditer(rb'\.(core\.[A-Za-z0-9_]+|steam_host\.[A-Za-z0-9_]+)\x00', data):
        name = match.group(1).decode('ascii')
        header = match.end()
        size = int.from_bytes(data[header:header + 4], 'little')
        if not 0 < size < 2_000_000 or header + 4 + size > len(data):
            continue
        payload = data[header + 4:header + 4 + size]
        row = {'name': name, 'record_rva': pe.get_rva_from_offset(match.start()),
               'payload_size': size,
               'payload_sha256': hashlib.sha256(payload).hexdigest()}
        row['name_lea_references'] = references.get(row['record_rva'] + 1, [])
        if name in ('core.gather', 'core.gather_sources', 'core.gather_requirements',
                    'core.quest_state', 'core.quests', 'core.quest_navigation',
                    'core.contextual_interaction', 'steam_host.retail_field_gather'):
            constants = []
            for candidate in re.finditer(rb'[au]([^\x00\x01-\x08\x0b-\x1f]{3,1200})\x00', payload):
                try:
                    value = candidate.group(1).decode('utf-8')
                except UnicodeDecodeError:
                    continue
                constants.append(value)
            row['string_candidates'] = list(dict.fromkeys(constants))
        modules.append(row)
    return {'path': str(path), 'sha256': hashlib.sha256(data).hexdigest(),
            'size': len(data), 'image_base': pe.OPTIONAL_HEADER.ImageBase,
            'image_size': pe.OPTIONAL_HEADER.SizeOfImage,
            'sections': sections, 'runtime_function_count': len(functions),
            'exports': exports, 'activity_identifiers': strings, 'module_records': modules,
            'interpretation': 'Static identifiers only; game semantics unverified.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original', type=Path)
    parser.add_argument('--stdout', action='store_true', help='Emit JSON without writing files')
    parser.add_argument('--modules-only', action='store_true')
    args = parser.parse_args()
    paths = [args.original / 'Aion2Bot.exe', args.original / 'native/runtime/Aion2Runtime.dll']
    report = {'method': 'static_read_only', 'executed_original': False,
              'binaries': [inspect(path) for path in paths]}
    if args.modules_only:
        for binary in report['binaries']:
            binary.pop('activity_identifiers', None)
    if args.stdout:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    output = BASE / 'native_analysis/activity_binary_inventory.json'
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    for binary in report['binaries']:
        print(Path(binary['path']).name, 'identifiers:', len(binary['activity_identifiers']),
              'functions:', binary['runtime_function_count'])
        for item in binary['activity_identifiers']:
            if '.' in item['identifier']:
                print(item['identifier'])
    print('Report:', output)


if __name__ == '__main__':
    main()
