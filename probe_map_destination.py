"""Copia somente codigo para analisar a representacao do destino do mapa.
Nao envia entradas, nao chama funcoes e nao escreve no processo do jogo.
"""
import ctypes
import json
import sys
import time
from pathlib import Path
from probe_pathfind import find_pid
from aion.native_memory import ReadOnlyProcess

BASE = Path(__file__).resolve().parent
IMAGE = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
RANGES = ((0x8D60000, 0x8DB0000), (0x93ED000, 0x93F0000),
          (0x9048000, 0x904A000), (0x9EFA000, 0x9EFC000))
PAGE = 4096

def main():
    k = ctypes.windll.kernel32
    h = k.GetStdHandle(-10)
    mode = ctypes.c_uint32()
    if k.GetConsoleMode(h, ctypes.byref(mode)):
        k.SetConsoleMode(h, (mode.value & ~0x40) | 0x80)
    offsets = [off for start, end in RANGES for off in range(start, end, PAGE)]
    pages = {}
    with ReadOnlyProcess(find_pid(), IMAGE, max_bytes=1 << 28) as process:
        if process.image_size != 428019712:
            raise SystemExit('Versao diferente da analisada; captura cancelada.')
        def sweep():
            for off in offsets:
                if off in pages:
                    continue
                try:
                    pages[off] = process.read(process.base + off, PAGE)
                except OSError:
                    pass
        sweep()
        print('Paginas lidas:', len(pages), 'de', len(offsets), flush=True)
        print('>>> AGORA: clique com o botao direito em um ponto vazio do mapa; depois em um spot de coleta (30 s).', flush=True)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and len(pages) < len(offsets):
            before = len(pages)
            sweep()
            if len(pages) != before:
                print('Paginas lidas:', len(pages), 'de', len(offsets), flush=True)
            time.sleep(0.25)
        result = {'image_size': process.image_size, 'page_size': PAGE,
                  'ranges': RANGES, 'pages': {hex(off): raw.hex() for off, raw in sorted(pages.items())},
                  'missing': [off for off in offsets if off not in pages]}
    out = BASE / 'native_analysis' / 'map_destination_code.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result), encoding='utf-8')
    print('Final:', len(pages), 'de', len(offsets))
    print('Salvo em', out)

if __name__ == '__main__':
    main()
