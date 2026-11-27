"""Somente leitura: lista funções registradas do jogo ligadas a deslocamento automático.

Procura objetos 'Function' cujo nome contenha palavras-chave (AutoMove, MoveTo, Destination,
WorldMap, Navigat, PathFind, Waypoint...). Para cada uma salva a classe dona e o ponteiro nativo.
Salva native_analysis/automove_functions.json. Nenhuma ação é enviada ao jogo.
"""
import json, struct, sys
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry
from aion.name_pool import NamePoolReader

KEYS = ('automove', 'moveto', 'destination', 'worldmap', 'navigat', 'pathfind', 'waypoint',
        'autorun', 'movetarget', 'gotolocation', 'teleport', 'mappin', 'mapmarker', 'rightclick')
OUT = BASE / 'native_analysis' / 'automove_functions.json'

reader = MacroReader(BASE, find_pid(), None)
found = []
import collections
errors = collections.Counter(); first_errors = {}; scanned = 0; functions_seen = 0
with reader.process(1 << 30) as process:
    registry = ObjectRegistry(process, reader.roots)
    total = registry.count
    print('Objetos no registro:', total)
    for i in range(1, total):
        try:
            if registry.names.budget < 8192:
                # Diagnóstico longo: renova o orçamento do leitor de nomes (o limite protege leituras normais).
                registry.names = NamePoolReader(process.read, registry.names.pool)
            addr, _ = registry.slot(i)
            if not addr: continue
            header = process.read(addr, 40)
            name = registry.names.resolve(struct.unpack_from('<I', header, 24)[0])
            scanned += 1
            low = name.lower()
            if not any(k in low for k in KEYS): continue
            obj = registry.object(addr)
            outer = struct.unpack_from('<Q', header, 32)[0]
            owner = ''
            if outer:
                try: owner = registry.names.resolve(struct.unpack_from('<I', process.read(outer, 40), 24)[0])
                except Exception: owner = '?'
            row = {'name': name, 'class': obj['class_name'], 'owner': owner, 'index': i}
            if obj['class_name'] == 'Function' and obj['class_size'] >= 224:
                native = struct.unpack('<Q', process.read(addr + 216, 8))[0]
                row['native_rva'] = native - process.base if process.base <= native < process.base + process.image_size else None
            found.append(row)
        except Exception as exc:
            key = type(exc).__name__ + ': ' + str(exc)[:80]
            errors[key] += 1
            first_errors.setdefault(key, i)
            continue
print('Nomes lidos:', scanned, '| erros:', sum(errors.values()))
for k, v in errors.most_common(6): print('  ', v, 'x', k, '(primeiro no slot', first_errors[k], ')')
found.sort(key=lambda r: (r['class'] != 'Function', r['owner'], r['name']))
OUT.write_text(json.dumps(found, indent=1, ensure_ascii=False), 'utf-8')
for r in found:
    if r['class'] == 'Function':
        print(f"{r['owner']}.{r['name']}  nativo={hex(r['native_rva']) if r.get('native_rva') else '-'}")
print('Total:', len(found), '| funções:', sum(r['class'] == 'Function' for r in found))
print('Salvo em', OUT)
