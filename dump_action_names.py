"""Dump all action names bound in AionInputComponent."""
import argparse
import json
import struct
from pathlib import Path
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry, observe_player
from aion.reflection_fields import ReflectionSchema

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--output', type=Path, default='native_analysis/all_input_actions.json')
    args = parser.parse_args()
    reader = MacroReader(Path(__file__).resolve().parent, args.pid, None)
    names = []
    with reader.process(8388608) as process:
        player = observe_player(process, reader.roots)
        registry = ObjectRegistry(process, reader.roots)
        schema = ReflectionSchema(registry, max_bytes=1048576)
        pawn = registry.object(player['roles']['player']['address'])
        controller = schema.linked(pawn, 'Pawn', 'Controller')
        component = schema.linked(controller, 'Actor', 'InputComponent')
        storage, count, capacity = struct.unpack('<Qii', schema.read(component['address'] + 328, 16))
        pointers = schema.read(storage, count * 8)
        for offset in range(0, len(pointers), 8):
            address = struct.unpack_from('<Q', pointers, offset)[0]
            raw = schema.read(address, 25)
            index, serial = struct.unpack_from('<iI', raw, 16)
            try:
                action = registry.resolve_pair(index, serial)
                if action:
                    name, number = schema.name(schema.read(action['address'] + 24, 8))
                    names.append({'name': name, 'number': number, 'event': raw[24]})
            except Exception:
                pass
    distinct = sorted(list({x['name'] for x in names}))
    args.output.write_text(json.dumps({'distinct': distinct, 'total': len(names), 'all': names}, indent=2), encoding='utf8')
    print('Distinct actions:', distinct)

if __name__ == '__main__':
    main()
