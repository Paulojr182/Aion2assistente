"""Somente leitura: copia o código dos botões 'Mover automaticamente' do mapa e de quem eles chamam.

Segue chamadas diretas até 3 níveis a partir de cada botão. Salva native_analysis/automove_callees.json.
Nenhuma ação é enviada ao jogo.
"""
import json, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / 'analysis_deps'))
import capstone
from probe_pathfind import find_pid
from aion.native_memory import ReadOnlyProcess

IMAGE = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
ROOTS = {
    'MoveMapPopup/Monster/AbyssArtifact.OnAutoMoveClicked': 0x8298c60,
    'Exploration.OnAutoMoveClicked': 0x829a310,
    'QuestPopup.OnAutoMoveClicked': 0x829ba80,
    'NPCPopup.OnBtnAutoMoveClicked': 0x829b790,
    'RiftPopup.OnAutoMoveClicked': 0x829bec0,
    'JournalQuest.OnAutoMoveClicked': 0x83fbfa0,
    'FieldEvent.OnAutoMoveClicked': 0x83b9160,
    'TeleportArtifact.OnBtnAutoMoveClicked': 0x8298740,
}
SIZE = 0x600
OUT = BASE / 'native_analysis' / 'automove_callees.json'

md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
with ReadOnlyProcess(find_pid(), IMAGE, max_bytes=1 << 28) as p:
    if p.image_size != 428019712:
        raise SystemExit('Versão diferente da analisada.')
    code, edges = {}, {}
    def read(rva):
        if rva in code: return code[rva]
        data = b''
        for off in range(0, SIZE, 0x100):
            try: data += p.read(p.base + rva + off, 0x100)
            except Exception: break
        code[rva] = data
        return data
    # Até 2 minutos tentando páginas bloqueadas: abra o mapa e use 'mover automaticamente' se der.
    def explore(start):
        frontier = list(start)
        while frontier:
            rva, depth = frontier.pop()
            if rva in seen: continue
            raw = read(rva)
            if not raw: continue
            seen.add(rva)
            calls = []
            for ins in md.disasm(raw, rva):
                if ins.mnemonic in ('call', 'jmp') and ins.op_str.startswith('0x'):
                    t = int(ins.op_str, 16)
                    if 0 < t < p.image_size: calls.append(t)
                if ins.mnemonic in ('ret', 'int3') and ins.address > rva + 4: break
            edges[rva] = calls
            if depth < 4:
                frontier += [(t, depth + 1) for t in calls]
    seen = set()
    explore([(r, 0) for r in ROOTS.values()])
    print('>>> AGORA: no jogo, use o clique direito no mapa e os botões "Mover automaticamente"')
    print('>>> (monstro, NPC, missão...) algumas vezes. Tentando por 60 segundos...')
    end = time.monotonic() + 60
    while time.monotonic() < end:
        locked = [r for r, v in code.items() if not v]
        if not locked: break
        for r in locked: code.pop(r)
        explore([(r, 1) for r in locked])
        now = sum(1 for v in code.values() if not v)
        if now != len(locked): print('Bloqueadas restantes:', now)
        time.sleep(0.5)
    frontier = []
    while frontier:
        rva, depth = frontier.pop()
        if rva in seen: continue
        seen.add(rva)
        raw = read(rva)
        calls = []
        for ins in md.disasm(raw, rva):
            if ins.mnemonic in ('call', 'jmp') and ins.op_str.startswith('0x'):
                t = int(ins.op_str, 16)
                if 0 < t < p.image_size: calls.append(t)
            if ins.mnemonic in ('ret', 'int3') and ins.address > rva + 4: break
        edges[rva] = calls
        if depth < 3:
            frontier += [(t, depth + 1) for t in calls]
    print('Funções copiadas:', len(code), '| vazias (bloqueadas):', sum(1 for v in code.values() if not v))
OUT.write_text(json.dumps({'roots': {k: v for k, v in ROOTS.items()},
    'code': {hex(k): v.hex() for k, v in code.items()}, 'edges': {hex(k): [hex(x) for x in v] for k, v in edges.items()}}), 'utf-8')
print('Salvo em', OUT)
