"""Somente leitura: encontra quem fornece o gerenciador de deslocamento.
Salva um NOVO arquivo, preservando automove_start_callers.json.
Use o clique direito no mapa durante a janela de coleta de 30 segundos.
"""
import json, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from aion.native_memory import ReadOnlyProcess

IMAGE = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
TARGETS = {0x8d61c60: 'manager_destination_candidate', 0x8d71af0: 'manager_pending_request', 0x8d87660: 'manager_indexed_destination'}
DUMPS = (0x8d61c60, 0x8d713d4, 0x8d71ad2, 0x8d87660)
OUT = BASE / 'native_analysis' / 'automove_manager_callers.json'
PAGE = 4096

pid = int(sys.argv[1]) if len(sys.argv) > 1 else find_pid()
with ReadOnlyProcess(pid, IMAGE, max_bytes=1 << 32) as p:
    if p.image_size != 428019712:
        raise SystemExit('Versão diferente da analisada.')
    text_end = 0xC000000  # código fica abaixo disso nesta versão
    pages, missing = {}, set(range(0x1000, text_end, PAGE))
    def sweep():
        for off in sorted(missing):
            try:
                pages[off] = p.read(p.base + off, PAGE); missing.discard(off)
            except Exception:
                pass
    print('Lendo código (pode levar um minuto)...')
    sweep()
    print('Páginas lidas:', len(pages), '| bloqueadas:', len(missing))
    print('>>> AGORA: use o clique direito no mapa 3 ou 4 vezes (30 segundos)...')
    end = time.monotonic() + 30
    while time.monotonic() < end:
        before = len(pages); sweep()
        if len(pages) != before: print('Páginas lidas:', len(pages))
        time.sleep(0.5)
    hits = []
    import re
    opcode = re.compile(rb'[\xe8\xe9]')
    print('Procurando chamadas...')
    for off, page_raw in sorted(pages.items()):
        raw = page_raw + pages.get(off + PAGE, b'')[:4]
        for m in opcode.finditer(raw, 0, min(PAGE, len(raw) - 4)):
            i = m.start()
            dest = off + i + 5 + struct.unpack_from('<i', raw, i + 1)[0]
            if dest in TARGETS:
                hits.append({'target': TARGETS[dest], 'kind': 'call' if raw[i] == 0xE8 else 'jmp', 'rva': off + i})
    for h in hits:
        lo = (h['rva'] - 2048) // PAGE * PAGE
        blob = b''.join(pages.get(o, bytes(PAGE)) for o in range(lo, lo + 2 * PAGE, PAGE))
        h['context_start_rva'] = lo
        h['context'] = blob.hex()
    dumps = {}
    for rva in DUMPS:
        lo = rva // PAGE * PAGE
        dumps[hex(rva)] = {'start_rva': lo, 'code': b''.join(pages.get(o, bytes(PAGE)) for o in range(lo, lo + 2 * PAGE, PAGE)).hex()}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({'image_size': p.image_size, 'locked_pages': len(missing), 'hits': hits, 'dumps': dumps}, indent=1), 'utf-8')
    for h in hits:
        print(h['target'], h['kind'], hex(h['rva']))
    print('Chamadas encontradas:', len(hits))
    print('Salvo em', OUT)
