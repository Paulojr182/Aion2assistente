"""Bounded current-client comparison of recovered activity instructions."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import traceback
from aion.native_memory import ReadOnlyProcess
from aion.metadata_templates import InstructionTemplate


def find(process, definition):
    template = InstructionTemplate(definition['name'], definition['old_rva'],
                                   bytes.fromhex(definition['expected']),
                                   tuple(tuple(p) for p in definition['operands']), definition['radius'])
    pattern = template.pattern()
    low = max(0, template.old_rva-template.radius) // 4096 * 4096
    high = min(process.image_size, template.old_rva+template.radius+len(template.expected))
    matches = {}
    carry = b''
    for rva in range(low, high, 4096):
        try:
            raw = process.read(process.base + rva, min(4096, process.image_size-rva))
        except OSError:
            carry = b''
            continue
        joined = carry + raw
        origin = rva-len(carry)
        for match in pattern.finditer(joined):
            candidate = origin+match.start()
            if abs(candidate-template.old_rva) <= template.radius:
                matches[candidate] = match.group()
        carry = joined[-(len(template.expected)-1):]
    result = {'name': template.name, 'old_rva': template.old_rva,
              'matches': len(matches), 'size': len(template.expected)}
    if len(matches) == 1:
        rva, raw = next(iter(matches.items()))
        if process.read(process.base+rva, len(raw)) != raw:
            raise ValueError('Code changed during verification')
        result.update(rva=rva, relative_targets=template.targets(raw, rva, process.image_size), current=raw.hex())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--templates', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.stdout = args.output.open('w', encoding='utf-8', buffering=1)
    definitions = json.loads(args.templates.read_text('utf-8'))
    image = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
    with ReadOnlyProcess(args.pid, image, max_bytes=268435456) as process:
        results = []
        for definition in definitions:
            # Each check is independently bounded; preliminary results survive
            # failure and can be inspected while analysis continues.
            result = find(process, definition)
            results.append(result)
            print(json.dumps(result), flush=True)
        print(json.dumps({'session': process.session, 'bytes_read': process.used,
                          'game_actions_executed': False, 'finished': True}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stdout)
        raise SystemExit(1)
