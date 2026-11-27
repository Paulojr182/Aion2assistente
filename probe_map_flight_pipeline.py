"""Somente leitura: construtor de pedido e dados de rota durante voo pelo mapa."""
import json
import struct
import time
from pathlib import Path
from probe_pathfind import find_pid
from probe_map_destination_state import resolve_manager
from aion.macro_reader import MacroReader
from aion.native_player import observe_player

BASE = Path(__file__).resolve().parent

def buffers(process, raw, offsets):
    result = {}
    for off in offsets:
        pointer, count = struct.unpack_from('<Qi', raw, off)
        value = {'pointer': pointer, 'count': count}
        if pointer >= 65536 and 0 < count <= 32:
            try:
                value['prefix'] = process.read(pointer, min(1024, count * 32)).hex()
            except OSError as exc:
                value['read_error'] = type(exc).__name__
        result[hex(off)] = value
    return result

def main():
    reader = MacroReader(BASE, find_pid(), None)
    result = {'schema': 1, 'duration': 20, 'code_pages': {}, 'samples': []}
    out = BASE / 'native_analysis' / 'map_flight_pipeline.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    with reader.process(8 << 20) as process:
        if process.image_size != 428019712:
            raise SystemExit('Imagem diferente da analisada.')
        pawn = observe_player(process, reader.roots)['roles']['player']['address']
        identity = resolve_manager(process, reader.roots)
        for off in (0x81A8000, 0x81A9000, 0x8D70000, 0x8D71000, 0x8D72000, 0x8D13000, 0x8D14000):
            try:
                result['code_pages'][hex(off)] = process.read(process.base + off, 4096).hex()
            except OSError:
                result['code_pages'][hex(off)] = None
    print('>>> AGORA: clique pelo MAPA em destino alto e CONFIRME a troca para voo (20 segundos).', flush=True)
    print('Nao execute o teste de coleta junto. Esta captura apenas observa o voo do mapa.', flush=True)
    started = time.monotonic()
    try:
        while time.monotonic() - started < 20:
            with reader.process(8 << 20) as process:
                if resolve_manager(process, reader.roots) != identity:
                    raise ValueError('Sessao mudou; captura interrompida.')
                if observe_player(process, reader.roots)['roles']['player']['address'] != pawn:
                    raise ValueError('Personagem mudou; captura interrompida.')
                manager = identity[2]
                request = process.read(manager + 0x320, 0x290)
                info = process.read(pawn + 0x1760, 0x1E0)
                movement = struct.unpack('<Q', process.read(pawn + 968, 8))[0]
                sample = {'t': round(time.monotonic() - started, 3),
                    'manager_320': request.hex(), 'pawn_1760': info.hex(),
                    'movement_modes': list(process.read(movement + 545, 2)),
                    'manager_buffers': buffers(process, request, (0x58, 0x68, 0x78, 0x88, 0x130, 0x140)),
                    'pawn_buffers': buffers(process, info, (0x60, 0x70, 0x80, 0x90, 0x138, 0x148))}
                result['samples'].append(sample)
                # Retry only code pages unavailable at the initial pass.
                for off, raw in list(result['code_pages'].items()):
                    if raw is None:
                        try:
                            result['code_pages'][off] = process.read(process.base + int(off, 16), 4096).hex()
                        except OSError:
                            pass
            time.sleep(0.2)
    except Exception as exc:
        result['error'] = str(exc)
        raise
    finally:
        out.write_text(json.dumps(result, indent=1), encoding='utf-8')
        print('Final:', len(result['samples']), 'amostras. Salvo em', out)

if __name__ == '__main__':
    main()
