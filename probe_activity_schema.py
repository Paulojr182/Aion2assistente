"""Read current reflected quest/gather/interaction layouts; no game actions."""
import argparse
import json
from pathlib import Path
import struct
import sys
import traceback
from aion.native_memory import ReadOnlyProcess
from aion.metadata_templates import InstructionTemplate
from aion.native_metadata import recover_observation
from aion.native_player import observe_player, ObjectRegistry
from aion.reflection_fields import ReflectionSchema
from aion.native_scene import observe_scene
from aion.native_quests import observe_quests
from aion.native_gather_sources import observe_gather_sources

BASE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.output:
        sys.stdout = args.output.open('w', encoding='utf-8', buffering=1)
    definitions = json.loads((BASE / 'metadata_templates.json').read_text('utf-8'))
    templates = tuple(InstructionTemplate(d['name'], d['old_rva'], bytes.fromhex(d['expected']),
                                        tuple(tuple(p) for p in d['operands']), d['radius'])
                      for d in definitions)
    image = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
    with ReadOnlyProcess(args.pid, image, max_bytes=134217728) as process:
        roots, recovery = recover_observation(process, templates, wide=True)
        if roots is None:
            print(json.dumps({'ok': False, 'finished': True, 'game_actions_executed': False,
                              'stage': 'metadata_unavailable',
                              'session': process.session, 'recovery': recovery,
                              'bytes_read': process.used}, indent=2))
            return 2
        player = observe_player(process, roots)
        result = {'session': process.session, 'roots': roots, 'game_actions_executed': False,
                  'player_present': player['player_present'], 'schemas': {}}
        if player['player_present']:
            registry = ObjectRegistry(process, roots)
            registry.allow_widgets(player['roles']['player']['class_address'])
            schema = ReflectionSchema(registry, max_bytes=2097152)
            session = registry.object(player['roles']['session']['address'])
            for name in ('QuestSystem', 'GatherSystem', 'ItemSystem', 'TargetingSystem', 'PlayerActionSystem'):
                obj = schema.linked(session, 'AionCharSession', name)
                if obj is None:
                    result['schemas'][name] = None
                    continue
                fields = []
                owner_address = obj['class_address']
                for _ in range(32):
                    if not owner_address:
                        break
                    info = registry.class_info(owner_address)
                    for field in schema.own_fields(owner_address, info['size'],
                                                   struct.unpack_from('<Q', info['raw'], 80)[0]):
                        fields.append({'owner': info['name'], 'name': field.name,
                                       'kind': field.kind, 'offset': field.offset,
                                       'stride': field.stride, 'count': field.count})
                    owner_address = info['parent']
                result['schemas'][name] = {'object': obj, 'fields': fields}
            schema.verify()
            registry.verify()
            result['scene'] = observe_scene(process, roots, report_limit=128, known_keys_only=True)
            try:
                result['quests'] = observe_quests(process, roots, BASE)
                result['quest_container_evidence'] = []
                for record in result['quests'].get('records', []):
                    container = record['definition_container']
                    if not container:
                        continue
                    raw = process.read(container, 20)
                    definition, = struct.unpack_from('<I', raw)
                    storage, count = struct.unpack_from('<Qi', raw, 8)
                    row = {'index_key': record['index_key'], 'definition_u32': definition,
                           'stage_count': count, 'header': raw.hex()}
                    if 0 <= record['stage_index'] < count <= 128:
                        stage = process.read(storage+record['stage_index']*16, 16)
                        stage_pointer = struct.unpack_from('<Q', stage)[0]
                        row['stage_entry'] = stage.hex()
                        if stage_pointer:
                            row['stage_data'] = process.read(stage_pointer, 64).hex()
                    result['quest_container_evidence'].append(row)
            except Exception as exc:
                result['quests'] = {'error': str(exc), 'game_actions_executed': False}
            result['activity_accessor_evidence'] = {}
            observed = json.loads((BASE/'native_analysis/activity_code_live.json').read_text('utf-8'))
            if observed[-1].get('session') == process.session:
                for key, label in (('steam_host.retail_gather_profile:0x9e7f1de', 'gather_sources'),
                                   ('steam_host.retail_environment_profile:0x93ad212', 'environment_definitions')):
                    anchor = next(a for a in observed if a.get('name') == key)
                    raw = bytes.fromhex(anchor['current'])
                    if process.read(process.base+anchor['rva'], len(raw)) != raw:
                        raise ValueError('Activity source accessor changed')
                    target = anchor['relative_targets'][0]
                    result['activity_accessor_evidence'][label] = {
                        'rva': target, 'code': process.read(process.base+target, 1024).hex()}
            if (BASE/'activity_table_accessors.json').exists():
                try:
                    result['gathering'] = observe_gather_sources(process, roots, BASE)
                except Exception as exc:
                    result['gathering'] = {'error': str(exc), 'type': type(exc).__name__,
                                           'details': getattr(exc, 'details', {}),
                                           'traceback': traceback.format_exc()}
            result['movement_functions'] = []
            pawn = registry.object(player['roles']['player']['address'])
            pawn_vtable = struct.unpack('<Q', process.read(pawn['address'], 8))[0]
            movement_entry = struct.unpack('<Q', process.read(pawn_vtable+0x860, 8))[0]
            result['movement_virtual'] = {'vtable_offset': 0x860,
                                          'rva': movement_entry-process.base,
                                          'code': process.read(movement_entry, 512).hex()}
            klass = pawn['class_address']
            for _ in range(32):
                if not klass:
                    break
                info = registry.class_info(klass)
                if info['name'] in ('Pawn', 'AionCharacter', 'Character', 'AionPc'):
                    child = struct.unpack_from('<Q', info['raw'], 72)[0]
                    visited = set()
                    while child:
                        if child in visited or len(visited) >= 1024:
                            raise ValueError('Reflected function chain invalid')
                        visited.add(child)
                        obj = registry.object(child)
                        header = process.read(child, 224)
                        name = registry.names.resolve(struct.unpack_from('<I', header, 24)[0])
                        if name in ('AddMovementInput', 'GetActorLocation', 'GetActorRotation', 'GetControlRotation'):
                            candidates = {}
                            for offset in (216, 224):
                                ptr = struct.unpack('<Q', process.read(child+offset, 8))[0]
                                if process.base <= ptr < process.base+process.image_size-1024:
                                    candidates[str(offset)] = {'rva': ptr-process.base,
                                                               'code': process.read(ptr, 1024).hex()}
                            result['movement_functions'].append({'owner': info['name'], 'name': name,
                                                                 'object': obj, 'header': header.hex(),
                                                                 'native_candidates': candidates})
                        child = struct.unpack_from('<Q', header, 40)[0]
                klass = info['parent']
        result['bytes_read'] = process.used
        result.update(ok=True, finished=True, stage='activity_schema_observed')
        print(json.dumps(result, indent=2))
        return 0


def entrypoint():
    try:
        return main()
    except Exception as exc:
        print(json.dumps({'ok': False, 'finished': True, 'game_actions_executed': False,
                          'stage': 'error', 'error_type': type(exc).__name__,
                          'error': str(exc), 'errno': getattr(exc, 'errno', None)}, indent=2))
        return 1


if __name__ == '__main__':
    raise SystemExit(entrypoint())
