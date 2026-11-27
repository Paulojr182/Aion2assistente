"""Somente leitura: copia a região de código do deslocamento automático do personagem
(0x9280000..0x9400000) para análise offline. Durante 40 s, use o clique direito no mapa
algumas vezes (o jogo só libera a leitura do código que já executou).
Salva native_analysis/char_region.bin. Nenhuma ação é enviada ao jogo.
"""
import ctypes, json, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from aion.native_memory import ReadOnlyProcess

IMAGE = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
START, END, PAGE = 0x9280000, 0x9400000, 4096
OUT = BASE / 'native_analysis' / 'char_region.bin'
k = ctypes.windll.kernel32; h = k.GetStdHandle(-10); m = ctypes.c_uint32()
if k.GetConsoleMode(h, ctypes.byref(m)): k.SetConsoleMode(h, (m.value & ~0x40) | 0x80)

with ReadOnlyProcess(find_pid(), IMAGE, max_bytes=1 << 30) as p:
    if p.image_size != 428019712:
        raise SystemExit('Versão diferente da analisada.')
    pages = {}
    def sweep():
        for off in range(START, END, PAGE):
            if off in pages: continue
            try: pages[off] = p.read(p.base + off, PAGE)
            except Exception: pass
    sweep(); total = (END - START) // PAGE
    print('Páginas lidas:', len(pages), 'de', total)
    print('>>> AGORA: use o clique direito no mapa 4 ou 5 vezes, em pontos diferentes (40 s)...')
    end = time.monotonic() + 40
    while time.monotonic() < end and len(pages) < total:
        n = len(pages); sweep()
        if len(pages) != n: print('Páginas lidas:', len(pages), 'de', total)
        time.sleep(0.25)
OUT.write_bytes(b''.join(pages.get(off, bytes(PAGE)) for off in range(START, END, PAGE)))
OUT.with_suffix('.json').write_text(json.dumps({'start_rva': START, 'end_rva': END,
    'missing': [off for off in range(START, END, PAGE) if off not in pages]}), 'utf-8')
print('Final:', len(pages), 'de', total, '| Salvo em', OUT)
