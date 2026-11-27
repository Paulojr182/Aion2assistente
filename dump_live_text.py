"""Somente leitura: copia a imagem de código decifrada do processo do jogo e procura escritas em +0x221 (MovementMode)."""
import argparse
import json
import re
import sys
from pathlib import Path
BASE = Path(__file__).resolve().parent
from aion.native_memory import ReadOnlyProcess

EXE = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
CHUNK = 1 << 20
TEXT_RVA, TEXT_SIZE = 0x1000, 0x18de58ad


def dump(pid, path):
    bad = 0
    with ReadOnlyProcess(pid, EXE, max_bytes=TEXT_SIZE + (64 << 20)) as p, open(path, 'wb') as f:
        pos = 0
        while pos < TEXT_SIZE:
            n = min(CHUNK, TEXT_SIZE - pos)
            try:
                f.write(p.read(p.base + TEXT_RVA + pos, n))
            except Exception:
                # tenta em páginas de 4 KiB
                for q in range(0, n, 4096):
                    try:
                        f.write(p.read(p.base + TEXT_RVA + pos + q, min(4096, n - q)))
                    except Exception:
                        f.write(bytes(min(4096, n - q)));bad += 1
            pos += n
    return bad


def scan(path):
    blob = Path(path).read_bytes()
    hits = []
    pats = {'imm': re.compile(rb'\xc6[\x80-\x87]\x21\x02\x00\x00([\x00-\x06])', re.S),
            'reg': re.compile(rb'\x88[\x80-\xbf]\x21\x02\x00\x00', re.S)}
    for kind, pat in pats.items():
        for m in pat.finditer(blob):
            hits.append({'kind': kind, 'rva': TEXT_RVA + m.start(), 'imm': m.group(1)[0] if kind == 'imm' else None})
    return hits


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--pid', type=int, required=True)
    ap.add_argument('--image', default=str(BASE / 'native_analysis/live_text.bin'))
    a = ap.parse_args()
    bad = dump(a.pid, a.image)
    hits = scan(a.image)
    (BASE / 'native_analysis/movement_mode_writers.json').write_text(json.dumps(hits, indent=1), 'utf-8')
    print('unreadable pages', bad, 'hits', len(hits))
    for h in hits[:80]:
        print(h)
