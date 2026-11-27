"""Read-only: dump the action state/listener tables the axis handler notifies. Never calls game code."""
import argparse
import json
import struct
from pathlib import Path
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry


def rd(process, address, size):
    return process.read(address, size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = {'game_actions_executed': False}
    try:
        reader = MacroReader(Path(__file__).resolve().parent, args.pid, None)
        with reader.process(8388608) as process:
            registry = ObjectRegistry(process, reader.roots)
            index, serial = struct.unpack('<ii', rd(process, process.base + reader.roots['global_weak_rva'], 8))
            game = registry.resolve_pair(index, serial)
            result['game_object'] = {'address': game['address'], 'class': game['class_name']}
            hub = struct.unpack('<Q', rd(process, game['address'] + 0x418, 8))[0]
            result['hub'] = hub
            # state table: data +0x1a0, num +0x1a8, stride 72, key byte at 0, state byte at +8
            data, num = struct.unpack('<Qi', rd(process, hub + 0x1a0, 12))
            states = {}
            if data and 0 < num <= 512:
                raw = rd(process, data, num * 72)
                for i in range(num):
                    key = raw[i * 72]
                    states.setdefault(key, []).append(raw[i * 72 + 8])
            result['state_entries'] = {str(k): v for k, v in states.items() if k in (1, 2, 4, 255)}
            result['state_entry_count'] = num
            # listener table: data +0x1f0, num +0x1f8, stride 48, key byte at 0, instance at +8
            data, num = struct.unpack('<Qi', rd(process, hub + 0x1f0, 12))
            result['listener_table_count'] = num
            listeners = {}
            if data and 0 < num <= 512:
                raw = rd(process, data, num * 48)
                for i in range(num):
                    key = raw[i * 48]
                    if key not in (1, 2):
                        continue
                    arr, count = struct.unpack_from('<Qi', raw, i * 48 + 8)[0], struct.unpack_from('<i', raw, i * 48 + 24)[0]
                    entries = []
                    if arr and 0 < count <= 32:
                        block = rd(process, arr, count * 16)
                        for j in range(count):
                            obj, flag = struct.unpack_from('<Qi', block, j * 16)
                            item = {'object': obj, 'flag': flag}
                            try:
                                vtable = struct.unpack('<Q', rd(process, obj, 8))[0]
                                target = struct.unpack('<Q', rd(process, vtable + 0x60, 8))[0]
                                item['handler_rva'] = target - process.base
                                item['vtable_rva'] = vtable - process.base
                            except (OSError, ValueError, RuntimeError) as exc:
                                item['error'] = str(exc)
                            entries.append(item)
                    listeners[str(key)] = {'listener_count': count, 'entries': entries}
            result['listeners'] = listeners
    except (OSError, ValueError, RuntimeError, KeyError, struct.error) as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf8')
    print(json.dumps({key: value for key, value in result.items()}, ensure_ascii=True)[:1500])


if __name__ == '__main__':
    main()
