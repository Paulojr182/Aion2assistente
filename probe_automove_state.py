"""Somente leitura: o que o clique direito no mapa grava no personagem.

Fase 1 (25 s): grava o bloco de deslocamento automático do personagem (+0x1700..+0x1A00)
            enquanto você usa o clique direito no mapa (um ponto no chão e um alto, se der).
Fase 2: procura no código instruções que gravam nos campos +0x1828 (destino) e +0x1880/+0x1881 (modo).
Salva native_analysis/automove_state.json. Nenhuma ação é enviada ao jogo.
"""
import json, re, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from aion.native_memory import ReadOnlyProcess
from aion.macro_reader import MacroReader
from aion.native_player import observe_player

IMAGE = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
LO, HI = 0x1700, 0x1A00
OUT = BASE / 'native_analysis' / 'automove_state2.json'
PAGE = 4096

pid = find_pid()
reader = MacroReader(BASE, pid, None)
with reader.process(2097152) as process:
    pawn = observe_player(process, reader.roots)['roles']['player']['address']
samples = []
print('>>> FASE 1: use o clique direito no mapa agora (25 segundos). Marque um ponto no chão,')
print('>>> espere ele andar um pouco, depois marque um ponto alto/que precise voar, se tiver.')
end = time.monotonic() + 25
while time.monotonic() < end:
    with reader.process(1048576) as process:
        raw = process.read(pawn + LO, HI - LO)
    samples.append({'t': round(time.monotonic(), 2), 'raw': raw.hex()})
    time.sleep(0.25)
first = bytes.fromhex(samples[0]['raw'])
changed = sorted({(i // 8) * 8 + LO for s in samples[1:] for i, (a, b) in enumerate(zip(first, bytes.fromhex(s['raw']))) if a != b})
print('Campos que mudaram:', [hex(c) for c in changed][:60])

print('>>> FASE 2: procurando no código quem grava esses campos (pode levar 1 minuto)...')
hits = []
with ReadOnlyProcess(pid, IMAGE, max_bytes=1 << 32) as p:
    if p.image_size != 428019712:
        raise SystemExit('Versão diferente da analisada.')
    pages = {}
    for off in range(0x1000, 0xC000000, PAGE):
        try: pages[off] = p.read(p.base + off, PAGE)
        except Exception: pass
    # disp32 0x1828 / 0x1880 / 0x1881 em instruções de escrita (mov/movups/movsd [reg+disp32], ...)
    wanted = {0x1760: 'state1760', 0x1770: 'flag1770', 0x1810: 'goal1810', 0x1881: 'mode1881'}
    pats = {k: re.compile(re.escape(struct.pack('<I', k))) for k in wanted}
    for off, raw in pages.items():
        for k, rx in pats.items():
            for m in rx.finditer(raw):
                i = m.start()
                if i < 3: continue
                pre = raw[max(0, i - 4):i]
                # mov byte/word/dword/qword [r+disp32] ou movups/movsd: opcode C6/C7/88/89 ou 0F 11
                # só gravações com imediato (C6) ou vetor (0F 11) para limitar o volume
                if len(pre) >= 3 and (pre[-2] in (0xC6, 0x11) or pre[-3] in (0xC6, 0x11)):
                    hits.append({'field': wanted[k], 'rva': off + i, 'prefix': pre.hex()})
    for h in hits:
        lo = (h['rva'] - 2048) // PAGE * PAGE
        h['context_start_rva'] = lo
        h['context'] = b''.join(pages.get(o, bytes(PAGE)) for o in range(lo, lo + 2 * PAGE, PAGE)).hex()
    print('Possíveis gravações:', len(hits), '| páginas lidas:', len(pages))
OUT.write_text(json.dumps({'pawn_window': [LO, HI], 'changed': changed, 'samples': samples, 'hits': hits}), 'utf-8')
print('Salvo em', OUT)
