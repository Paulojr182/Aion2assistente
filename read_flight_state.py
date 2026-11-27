"""Leitura somente leitura do estado de movimento/voo do personagem local. Nenhuma ação é enviada ao jogo."""
import argparse
import json
import struct
from pathlib import Path
from aion.macro_reader import MacroReader
from aion.native_player import observe_player, ObjectRegistry
from aion.reflection_fields import ReflectionSchema

KEYWORDS = ('mode', 'fly', 'flight', 'glide', 'fall', 'swim', 'walking', 'velocity', 'gravity', 'airborne')


def dump(process, roots):
    player = observe_player(process, roots)
    if not player['player_present']:
        return {'ok': False, 'error': 'sem personagem'}
    registry = ObjectRegistry(process, roots)
    pawn = registry.object(player['roles']['player']['address'])
    schema = ReflectionSchema(registry, max_bytes=2097152, max_fields=512)
    out = {'session':process.session,'player_identity':(pawn['index'],pawn['serial']),
           'pawn_class': pawn['class_name'], 'components': {},'game_actions_executed':False}
    cands = {}
    addr = pawn['class_address']
    chain = []
    for _ in range(32):
        if not addr:
            break
        info = registry.class_info(addr)
        chain.append((addr, info))
        addr = info['parent']
    for caddr, info in chain:
        for f in schema.own_fields(caddr, info['size'], struct.unpack_from('<Q', info['raw'], 80)[0]):
            if f.kind == 'ObjectProperty' and f.count == 1 and f.stride == 8 and 'movement' in f.name.lower():
                cands[(info['name'], f.name)] = f.offset
    for (owner, name), off in cands.items():
        try:
            comp = schema.linked(pawn,owner,name,off)
            if comp is None:
                out['components'][name] = None
                continue
            entry = {'owner': owner, 'offset': off, 'class': comp['class_name'], 'fields': []}
            caddr = comp['class_address']
            for _ in range(32):
                if not caddr:
                    break
                cinfo = registry.class_info(caddr)
                fields = schema.own_fields(caddr, cinfo['size'], struct.unpack_from('<Q', cinfo['raw'], 80)[0])
                for f in fields:
                    if any(k in f.name.lower() for k in KEYWORDS) and f.kind in (
                            'ByteProperty', 'EnumProperty', 'BoolProperty', 'FloatProperty', 'DoubleProperty', 'IntProperty'):
                        schema.default_accessors(f)
                        raw = schema.read(comp['address'] + f.offset, min(f.stride, 8))
                        item = {'class': cinfo['name'], 'name': f.name, 'kind': f.kind, 'offset': f.offset,
                                'raw': raw.hex()}
                        if f.kind == 'EnumProperty':
                            try:
                                item['enum'] = schema.enum_values(f)
                            except Exception as exc:
                                item['enum_error'] = str(exc)
                        entry['fields'].append(item)
                caddr = cinfo['parent']
            out['components'][name] = entry
        except Exception as exc:
            out['components'][name] = {'error_type': type(exc).__name__, 'error': str(exc)}
    schema.verify()
    registry.verify()
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--output', default='native_analysis/flight_state_current.json')
    args = parser.parse_args()
    reader = MacroReader(Path(__file__).resolve().parent, args.pid, None)
    with reader.process(33554432) as process:
        result = dump(process, reader.roots)
    result['game_actions_executed'] = False
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), 'utf-8')
    print(json.dumps(result, ensure_ascii=False, default=str)[:3000])


if __name__ == '__main__':
    main()
