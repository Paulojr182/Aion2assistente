"""Compara as variáveis da ANIMAÇÃO do personagem: clique no mapa (anima) x rota do bot (desliza).

Só leitura nas duas fases; a fase B usa a mesma rota do jogo já testada (MoveToLocation).
Fase A (12 s): você usa o clique direito no mapa num ponto distante e deixa andar.
Fase B (10 s): o bot manda a rota até o recurso mais próximo.
Lê as variáveis refletidas (nomes e valores) da instância de animação da malha do personagem
e também do personagem e do componente de movimento. Salva native_analysis/anim_compare.json.
"""
import ctypes, json, math, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.native_flight import observe_flight_state
from aion.native_player import ObjectRegistry, observe_player
from aion.reflection_fields import ReflectionSchema

class AnimRegistry(ObjectRegistry):
    """Só neste diagnóstico: aceita também a metaclasse de Blueprint de animação."""
    def class_info(self, class_address):
        from aion.native_player import PlayerObservationError
        from aion.name_pool import pointer
        if self.names.budget < 16384:
            self.names.budget = 65536   # diagnóstico longo: renova o limite de leitura de nomes
        try:
            return super().class_info(class_address)
        except PlayerObservationError as exc:
            if (exc.details or {}).get('metaclass_name') != 'AnimBlueprintGeneratedClass':
                raise
        data = self.process.read(class_address, 96)
        name = self.names.resolve(struct.unpack_from('<I', data, 24)[0])
        size = struct.unpack_from('<i', data, 88)[0]
        if not 40 <= size <= 2097152:
            raise PlayerObservationError('Tamanho da classe não foi validado.')
        result = {'name': name, 'size': size, 'raw': data, 'parent': struct.unpack_from('<Q', data, 64)[0]}
        self.class_cache[class_address] = result
        return result


SIZES_EXTRA = {'Vector': 24}
SIMPLE = {'BoolProperty': 1, 'FloatProperty': 4, 'DoubleProperty': 8, 'ByteProperty': 1,
          'IntProperty': 4, 'EnumProperty': 1}


def disable_quick_edit():
    k = ctypes.windll.kernel32; h = k.GetStdHandle(-10); mode = ctypes.c_uint32()
    if k.GetConsoleMode(h, ctypes.byref(mode)): k.SetConsoleMode(h, (mode.value & ~0x40) | 0x80)


def layout(process, registry, schema, obj, stop_at=('Object',)):
    """Lista (nome, tipo, offset, máscara) das variáveis simples da classe e ancestrais."""
    fields = []; cur = obj['class_address']; seen = set()
    while cur and cur not in seen and len(seen) < 24:
        seen.add(cur)
        info = registry.class_info(cur)
        if info['name'] in stop_at: break
        if registry.names.budget < 16384:
            registry.names.budget = 65536
        try:
            for f in schema.own_fields(cur, info['size'], struct.unpack_from('<Q', info['raw'], 80)[0]):
                if (f.kind == 'StructProperty' and f.count == 1 and f.stride == 24
                        and any(k in f.name.lower() for k in ('input', 'accel', 'velocity', 'vector', 'move'))):
                    fields.append((f'{info["name"]}.{f.name}', 'Vector', f.offset, 0))
                    continue
                if f.kind in SIMPLE and f.count == 1:
                    mask = 0
                    if f.kind == 'BoolProperty':
                        raw = process.read(f.address, 0xa0)
                        for at in range(0x60, 0x9c):
                            fs, bo, bm, fm = raw[at:at + 4]
                            if fs == 1 and bo < 8 and bm and not (bm & (bm - 1)) and fm == bm:
                                mask = bm; offset = f.offset + bo; break
                        else:
                            continue
                    else:
                        offset = f.offset
                    fields.append((f'{info["name"]}.{f.name}', f.kind, offset, mask))
        except Exception:
            pass
        cur = info['parent']
    return fields


def read_values(process, address, fields):
    out = {}
    for name, kind, offset, mask in fields:
        raw = process.read(address + offset, SIMPLE.get(kind) or SIZES_EXTRA[kind])
        if kind == 'Vector':
            x, y, z = struct.unpack('<ddd', raw); v = round(math.hypot(x, y, z), 1)
        elif kind == 'BoolProperty': v = int(bool(raw[0] & mask))
        elif kind == 'FloatProperty': v = round(struct.unpack('<f', raw)[0], 2)
        elif kind == 'DoubleProperty': v = round(struct.unpack('<d', raw)[0], 2)
        elif kind == 'IntProperty': v = struct.unpack('<i', raw)[0]
        else: v = raw[0]
        out[name] = v
    return out


def main():
    disable_quick_edit()
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window)
    with reader.process(16777216) as process:
        pawn_addr = observe_player(process, reader.roots)['roles']['player']['address']
        registry = AnimRegistry(process, reader.roots)
        schema = ReflectionSchema(registry, max_bytes=2097152)
        pawn = registry.object(pawn_addr)
        mesh = schema.linked(pawn, 'Character', 'Mesh')
        anim = schema.linked(mesh, 'SkeletalMeshComponent', 'AnimScriptInstance')
        cmc = schema.linked(pawn, 'Character', 'CharacterMovement')
        targets = {'anim': (anim['address'], layout(process, registry, schema, anim)),
                   'pawn': (pawn_addr, layout(process, registry, schema, pawn, stop_at=('Actor',))),
                   'cmc': (cmc['address'], layout(process, registry, schema, cmc, stop_at=('ActorComponent',)))}
    print('Instância de animação:', anim['class_name'], '| variáveis:', {k: len(v[1]) for k, v in targets.items()})

    def record(seconds, label):
        rows = []; end = time.monotonic() + seconds
        while time.monotonic() < end:
            with reader.process(8388608) as process:
                row = {k: read_values(process, addr, fields) for k, (addr, fields) in targets.items()}
                row['pos'] = observe_flight_state(process, reader.roots, with_position=True)['position']['position']
            rows.append(row); time.sleep(0.3)
        print(f'  [{label}] {len(rows)} amostras')
        return rows

    print('>>> FASE A: abra o mapa, clique com o botão direito num ponto DISTANTE, feche o mapa e deixe andar.')
    print('>>> Gravando em 5 s, por 12 s...')
    time.sleep(5)
    a = record(12, 'mapa')
    input('>>> Pare o personagem longe de um recurso e pressione ENTER para a FASE B (rota do bot)...')
    transport = MacroTransport(reader)
    with reader.process(2097152) as process:
        start = observe_flight_state(process, reader.roots, with_position=True)['position']['position']
    rows = [r for r in reader.gather_sources().get('targets', ()) if r.get('position', {}).get('position_observed')]
    goal = tuple(min(rows, key=lambda r: math.dist(r['position']['position'], start))['position']['position'])
    transport.auto_move(transport.snapshot(), goal, execute=True)
    b = record(10, 'bot')

    def moving(rows):
        out = []
        for x, y in zip(rows, rows[1:]):
            if math.dist(x['pos'][:2], y['pos'][:2]) > 60: out.append(y)
        return out
    am, bm = moving(a), moving(b)
    diffs = []
    for part, (_, fields) in targets.items():
        for name, *_ in fields:
            va = {r[part][name] for r in am}; vb = {r[part][name] for r in bm}
            if va and vb and va.isdisjoint(vb):
                diffs.append((part, name, sorted(va)[:4], sorted(vb)[:4]))
    print('Vetores (tamanho), andando - mapa x bot:')
    for part, (_, fields) in targets.items():
        for name, kind, *_ in fields:
            if kind == 'Vector':
                va = [r[part][name] for r in am]; vb = [r[part][name] for r in bm]
                if va and vb:
                    print(f'   [{part}] {name}: mapa={sorted(va)[len(va)//2]}  bot={sorted(vb)[len(vb)//2]}')
    print('\nVariáveis DIFERENTES entre mapa (anima) e bot (desliza), andando:')
    for d in diffs: print(f'   [{d[0]}] {d[1]}: mapa={d[2]}  bot={d[3]}')
    out = BASE / 'native_analysis' / 'anim_compare.json'
    out.write_text(json.dumps({'anim_class': anim['class_name'], 'diffs': diffs, 'map': a, 'bot': b}, default=str), 'utf-8')
    print('Salvo em', out)


if __name__ == '__main__':
    main()
