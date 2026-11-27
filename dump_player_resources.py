"""Dump all resource container keys and values for player."""
import argparse
import struct
from pathlib import Path
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry, observe_player
from aion.resource_container import capture_resources

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pid', type=int, required=True)
    args = parser.parse_args()
    reader = MacroReader(Path(__file__).resolve().parent, args.pid, None)
    with reader.process(8388608) as process:
        player = observe_player(process, reader.roots)
        registry = ObjectRegistry(process, reader.roots)
        role = player['roles']['player']
        actor = registry.resolve_pair(role['index'], role['serial'])
        layout = reader.resources
        address = actor['address'] + layout['private_offset']
        raw = process.read(address, 8)
        private = struct.unpack('<Q', raw)[0]
        values = capture_resources(process.read, private + layout['container_offset'], max_slots=512, max_bytes=65536)
        print('Captured resource keys count:', len(values))
        output = {str(k): {"raw": v, "hex": f"0x{v:X}", "int32": v & 0xFFFFFFFF} for k, v in sorted(values.items())}
        import json
        out_path = Path(__file__).resolve().parent / "native_analysis" / "player_resource_keys.json"
        out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
        print(f"Salvo em {out_path}")


if __name__ == '__main__':
    main()
