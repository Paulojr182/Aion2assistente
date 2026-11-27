"""Somente leitura: acha todas as instruções do jogo que GRAVAM no estado de deslocamento
automático do personagem (+0x1760) e no bloco de destino (+0x1810..+0x1840).

Durante a varredura, use o clique direito no mapa algumas vezes (libera páginas de código).
Salva native_analysis/state3_writers.json. Nenhuma ação é enviada ao jogo.
"""
import json, re, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / 'analysis_deps'))
import capstone
from probe_pathfind import find_pid
from aion.native_memory import ReadOnlyProcess

IMAGE = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
OUT = BASE / 'native_analysis' / 'state3_writers.json'
PAGE = 4096
FIELDS = (0x1760, 0x1810, 0x1818, 0x1820, 0x1828, 0x1830, 0x1838)

md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); md.detail = True
with ReadOnlyProcess(find_pid(), IMAGE, max_bytes=1 << 33) as p:
    if p.image_size != 428019712:
        raise SystemExit('Versão diferente da analisada.')
    pages, missing = {}, set(range(0x1000, 0xC000000, PAGE))
    def sweep():
        for off in sorted(missing):
            try: pages[off] = p.read(p.base + off, PAGE); missing.discard(off)
            except Exception: pass
    print('Lendo código...'); sweep()
    print('Páginas:', len(pages), '| bloqueadas:', len(missing))
    print('>>> AGORA: use o clique direito no mapa 3 ou 4 vezes (30 s)...')
    end = time.monotonic() + 30
    while time.monotonic() < end:
        n = len(pages); sweep()
        if len(pages) != n: print('Páginas:', len(pages))
        time.sleep(0.5)
    print('Procurando gravações...')
    hits = []
    pats = [re.compile(re.escape(struct.pack('<I', f))) for f in FIELDS]
    for off, raw in pages.items():
        for rx in pats:
            for m in rx.finditer(raw):
                i = m.start()
                for back in range(2, 8):
                    start = i - back
                    if start < 0: continue
                    chunk = raw[start:start + 15]
                    ins = next(md.disasm(chunk, off + start), None)
                    if ins is None or ins.address + ins.size <= off + i + 3: continue
                    if ins.disp_offset != back or not ins.operands: continue
                    dst = ins.operands[0]
                    if (dst.type == capstone.x86.X86_OP_MEM and dst.mem.disp in FIELDS
                            and dst.mem.base not in (capstone.x86.X86_REG_RSP, capstone.x86.X86_REG_RIP)
                            and ins.mnemonic.startswith(('mov', 'movs', 'movup', 'movap', 'movdq', 'and', 'or', 'inc', 'dec', 'add', 'sub'))):
                        hits.append({'rva': ins.address, 'ins': f'{ins.mnemonic} {ins.op_str}'})
                    break
    uniq = {h['rva']: h for h in hits}
    hits = sorted(uniq.values(), key=lambda h: h['rva'])
    for h in hits:
        lo = (h['rva'] - 3072) // PAGE * PAGE
        h['context_start_rva'] = lo
        h['context'] = b''.join(pages.get(o, bytes(PAGE)) for o in range(lo, lo + 2 * PAGE, PAGE)).hex()
        print(hex(h['rva']), h['ins'])
    OUT.write_text(json.dumps({'hits': hits, 'locked_pages': len(missing)}), 'utf-8')
    print('Gravações encontradas:', len(hits), '| Salvo em', OUT)
