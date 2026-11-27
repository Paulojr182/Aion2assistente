"""Somente leitura: copia a região de código do AionPathFindComponent para análise offline.

Uso (jogo aberto, personagem logado, como administrador): python probe_pathfind_region.py
Nenhuma ação é enviada ao jogo.
"""
import json, sys
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from aion.native_memory import ReadOnlyProcess

IMAGE = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
START, END = 0x94C0000, 0x9500000   # funções próprias do componente ficam em 0x94e3d50..0x94f5340
OUT = BASE / 'native_analysis' / 'pathfind_region.bin'

pid = int(sys.argv[1]) if len(sys.argv) > 1 else find_pid()
with ReadOnlyProcess(pid, IMAGE, max_bytes=1 << 26) as p:
    print('Tamanho da imagem:', p.image_size)
    if p.image_size != 428019712:
        raise SystemExit('Versão diferente da analisada; rode RecalibrarVersao.cmd antes.')
    import time
    pages = {}
    def sweep():
        for off in range(START, END, 4096):
            if off in pages: continue
            try: pages[off] = p.read(p.base + off, 4096)
            except Exception: pass
    sweep()
    total = (END - START) // 4096
    print('Páginas lidas:', len(pages), 'de', total)
    if len(pages) < total:
        print('>>> AGORA: abra o mapa, clique com o botão direito em pontos diferentes e deixe o')
        print('>>> personagem andar. Repita 3 ou 4 vezes. Tentando por 40 segundos...')
        end = time.monotonic() + 40
        while time.monotonic() < end and len(pages) < total:
            before = len(pages); sweep()
            if len(pages) != before: print('Páginas lidas:', len(pages), 'de', total)
            time.sleep(0.1)
    parts = [pages.get(off, bytes(4096)) for off in range(START, END, 4096)]
    print('Final:', len(pages), 'de', total)
OUT.write_bytes(b''.join(parts))
(OUT.with_suffix('.json')).write_text(json.dumps({'start_rva': START, 'end_rva': END, 'image_size': 428019712}), 'utf-8')
print('Salvo em', OUT)
