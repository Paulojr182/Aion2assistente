"""SOMENTE LEITURA: copia bytes de codigo em RVAs dados (+chamadas diretas ate profundidade 2). Nao escreve nem chama nada."""
import json, sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent / "analysis_deps"))
from collections import deque
from pathlib import Path
BASE = Path(__file__).resolve().parent
from probe_pathfind import find_pid
from aion.macro_reader import MacroReader
from aion.input_consumer_diagnostic import direct_input_calls

ROOTS = []
GLOBAL = 0xEFCC008

def main():
    out = BASE / 'native_analysis' / 'code_dump_camera.json'; res = {'read_only': True, 'blocks': [], 'unreadable': []}
    try:
        reader = MacroReader(BASE, find_pid(), None)
        roots = []
        for ax in ('Camera_RotateY', 'Camera_RotateX'):
            for bnd in reader.bindings(ax).get('bindings', []):
                roots.append(bnd['method_rva']); res.setdefault('handlers', {}).setdefault(ax, []).append(bnd['method_rva'])
        print('Handlers da camera:', {k: [hex(x) for x in v] for k, v in res.get('handlers', {}).items()})
        with reader.process(16777216) as p:
            import struct
            obj = struct.unpack('<Q', p.read(p.base + GLOBAL, 8))[0]
            vt = struct.unpack('<Q', p.read(obj, 8))[0] if obj else 0
            slots = list(struct.unpack('<8Q', p.read(vt, 64))) if vt else []
            res['global'] = {'obj': obj, 'vtable_rva': vt - p.base if vt else None, 'slots_rva': [x - p.base for x in slots],
                             'obj_head_hex': p.read(obj, 512).hex() if obj else None}
            import time
            snaps = {}
            for fase in ('mouse_dentro', 'mouse_fora'):
                input(chr(10) + ('Pressione ENTER e em 5s deixe o MOUSE PARADO EM CIMA do jogo' if fase == 'mouse_dentro' else 'Agora deixe o MOUSE AQUI NO CONSOLE e pressione ENTER') + '...')
                if fase == 'mouse_dentro':
                    for i in range(5, 0, -1): print(i, '...', flush=True); time.sleep(1)
                snaps[fase] = p.read(obj, 4096).hex() if obj else None
            a, b = bytes.fromhex(snaps['mouse_dentro']), bytes.fromhex(snaps['mouse_fora'])
            res['global']['diff'] = [[i, a[i], b[i]] for i in range(len(a)) if a[i] != b[i]]
            res['global']['snaps'] = snaps
            print('Bytes diferentes (dentro x fora):', res['global']['diff'][:40])
            print('Objeto global:', hex(obj), 'vtable rva', hex(vt - p.base) if vt else None)
            q = deque([(p.base + r, 0) for r in roots] + [(x, 0) for x in slots[:4]]); seen = set()
            while q and len(seen) < 300:
                a, depth = q.popleft()
                if a in seen or not p.base <= a <= p.base + p.image_size - 4096: continue
                seen.add(a)
                try: code = p.read(a, 4096)
                except OSError as e: res['unreadable'].append(a - p.base); continue
                calls = direct_input_calls(code, a - p.base)
                res['blocks'].append({'rva': a - p.base, 'depth': depth, 'code_hex': code.hex(), 'direct_calls': calls})
                if depth < 2:
                    for c in calls: q.append((p.base + c, depth + 1))
        print('Blocos lidos:', len(res['blocks']))
    except (OSError, ValueError, RuntimeError) as exc:
        res['error'] = str(exc); print('Erro:', exc)
    finally:
        out.write_text(json.dumps(res), 'utf-8'); print('Salvo em', out)

if __name__ == '__main__': main()
