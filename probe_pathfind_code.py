"""Somente leitura: captura vtables/código dos componentes de rota do personagem.

Objetivo: achar a função nativa que grava o destino em
AionPathFindComponent+208 (vetor double X/Y/Z), usada pelo clique direito no mapa.

Uso (jogo aberto, personagem logado, terminal como administrador):
  python probe_pathfind_code.py
Nenhuma ação é enviada ao jogo.
"""
import json, struct, sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / 'analysis_deps'))
from probe_pathfind import find_pid
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry, observe_player
from aion.reflection_fields import ReflectionSchema

OUT = BASE / 'native_analysis' / 'pathfind_code.json'
SLOTS = 200
CODE = 1536
# Offsets que mudaram ao marcar destino no mapa (pathfind_probe.json).
PATHFIND_DEST = (0xD0, 0xD8, 0xE0)
FOLLOW_GOAL = (0x210, 0x218, 0x220)


def analyze(code, address):
    try:
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
    except ImportError:
        return None
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    hits, calls = [], []
    for ins in md.disasm(code, address):
        text = f'{ins.mnemonic} {ins.op_str}'
        for off in PATHFIND_DEST + FOLLOW_GOAL + (0x50, 0xF8):
            if f'+ {off:#x}]' in ins.op_str and ins.op_str.startswith(('qword ptr [', 'dword ptr [', 'xmmword ptr [', 'byte ptr [')):
                hits.append({'rva_off': ins.address - address, 'ins': text})
        if ins.mnemonic == 'call':
            calls.append(text)
    return {'writes_or_reads_dest': hits, 'calls': calls[:40]}


class RouteReader(MacroReader):
    # Diagnóstico de rota não usa o macro: registra o layout em vez de recusar.
    def validate_macro_code(self, process):
        self.image_size_seen = process.image_size
        self.macro_profile_size = self.state_profile.get('image_size')


def main():
    pid = int(sys.argv[1]) if len(sys.argv) > 1 else find_pid()
    reader = RouteReader(BASE, pid, None)
    print('Tamanho da imagem do jogo:', reader.image_size_seen, '| perfil do macro:', reader.macro_profile_size)
    result = {'game_actions_executed': False, 'pid': pid, 'image_size': reader.image_size_seen, 'macro_profile_image_size': reader.macro_profile_size}
    with reader.process(67108864) as process:
        lo, hi = process.base, process.base + process.image_size
        player = observe_player(process, reader.roots)
        if not player.get('player_present'):
            raise SystemExit('Entre no personagem.')
        registry = ObjectRegistry(process, reader.roots)
        schema = ReflectionSchema(registry, max_bytes=2097152)
        pawn = registry.object(player['roles']['player']['address'])
        objs = {}
        for name in ('CacheAionPathFindComponent', 'CachedPathFollowingComponent', 'MoveTrajectoryComponent'):
            o = schema.linked(pawn, 'AionCharacter', name)
            if o is not None:
                objs[name] = o
        def vtable(obj):
            vt = struct.unpack('<Q', process.read(obj['address'], 8))[0]
            raw = process.read(vt, SLOTS * 8)
            out = []
            for i in range(SLOTS):
                f = struct.unpack_from('<Q', raw, i * 8)[0]
                if not lo <= f < hi:
                    break
                out.append(f)
            return vt, out
        tables = {n: vtable(o) for n, o in objs.items()}
        base_vt = set(tables.get('MoveTrajectoryComponent', (0, []))[1])
        for name in ('CacheAionPathFindComponent', 'CachedPathFollowingComponent'):
            if name not in tables:
                continue
            vt, funcs = tables[name]
            entries = []
            for i, f in enumerate(funcs):
                inherited = f in base_vt
                entry = {'slot': i, 'rva': f - lo, 'inherited_from_actorcomponent': inherited}
                if not inherited:
                    try:
                        code = process.read(f, CODE)
                        entry['code'] = code.hex()
                        entry['analysis'] = analyze(code, f)
                    except Exception as exc:
                        entry['error'] = str(exc)
                entries.append(entry)
            obj = objs[name]
            result[name] = {'object': obj['address'], 'vtable_rva': vt - lo, 'slots': entries,
                            'object_bytes': process.read(obj['address'], min(obj['class_size'], 1024)).hex()}
    OUT.write_text(json.dumps(result, indent=1), 'utf-8')
    for name in ('CacheAionPathFindComponent', 'CachedPathFollowingComponent'):
        if name in result:
            own = [s for s in result[name]['slots'] if not s['inherited_from_actorcomponent']]
            cand = [s['slot'] for s in own if s.get('analysis') and s['analysis']['writes_or_reads_dest']]
            print(name, len(result[name]['slots']), 'slots,', len(own), 'próprios; candidatos:', cand)
    print('Salvo em', OUT)


if __name__ == '__main__':
    main()
