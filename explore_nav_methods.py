import json
import os
import sys
from pathlib import Path

# Add workspace to path
base = Path(r"C:\Users\Paulinho7\Documents\KingAion2_Recriado")
sys.path.insert(0, str(base))

from aion.native_memory import ReadOnlyProcess
from aion.native_player import ObjectRegistry, observe_player
from aion.reflection_fields import ReflectionSchema

output_file = base / "data" / "nav_exploration.json"

try:
    with open(base / "data" / "combat_session.json", "r") as f:
        sess = json.load(f)
    pid = sess.get("game_pid", 34960)

    # Let's inspect AION2.exe
    with ReadOnlyProcess(pid, r"AION2\Binaries\Win64\AION2.exe", max_bytes=67108864) as process:
        roots_path = base / "metadata_templates.json"
        # We need the roots. Let's get roots from MacroReader
        from aion.macro_reader import MacroReader
        reader = MacroReader(base, pid, None)
        with reader.process(33554432) as p:
            registry = ObjectRegistry(p, reader.roots)
            schema = ReflectionSchema(registry, max_bytes=2097152)
            player = observe_player(p, reader.roots)

            pawn_addr = player['roles']['player']['address']
            pawn = registry.object(pawn_addr)
            pawn_class = registry.class_info(pawn['class_address'])
            
            # Let's search name pool for AutoMove, Path, Nav, Waypoint, Map
            results = {
                'nav_functions': [],
                'pawn_functions': [],
                'controller_functions': [],
                'matching_names': []
            }

            # Search names in NamePool
            keywords = ['automove', 'moveto', 'pathfinding', 'waypoint', 'navmesh', 'worldmap', 'pinground', 'destination', 'setdestination', 'startautomove', 'stopautomove']
            name_pool = registry.names
            
            # Search functions on pawn and pawn ancestry
            ancestry = registry.ancestry(pawn)
            results['pawn_ancestry'] = [a['name'] for a in ancestry]

            # Let's get player controller
            session_obj = registry.object(player['roles']['session']['address'])
            game_obj = registry.object(player['roles']['game_instance']['address'])
            
            # Search all reflected UFunctions in the GObjects table
            # Iterate slots
            for slot_idx in range(min(registry.chunk_capacity * 1024, 600000)):
                try:
                    addr, _ = registry.slot(slot_idx)
                    if not addr:
                        continue
                    obj = registry.object(addr)
                    c_name = obj.get('class_name', '')
                    if c_name == 'Function':
                        # Read function name
                        header = p.read(addr, 40)
                        import struct
                        name_id = struct.unpack_from('<I', header, 24)[0]
                        fname = name_pool.resolve(name_id)
                        fname_lower = fname.lower()
                        if any(k in fname_lower for k in keywords):
                            owner_addr = struct.unpack_from('<Q', header, 32)[0]
                            owner_name = registry.object(owner_addr).get('class_name', '') if owner_addr else ''
                            results['nav_functions'].append({
                                'index': slot_idx,
                                'address': addr,
                                'name': fname,
                                'owner_class': owner_name
                            })
                except Exception:
                    pass

            output_file.write_text(json.dumps(results, indent=2), encoding='utf-8')

except Exception as e:
    import traceback
    output_file.write_text(json.dumps({'error': str(e), 'trace': traceback.format_exc()}, indent=2), encoding='utf-8')
