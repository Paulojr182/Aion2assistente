"""Rota do jogo (MoveToLocation) com a opção de ACELERAÇÃO ligada, em SEGUNDO PLANO.

Fase 1 (só leitura): lista as opções booleanas do componente de movimento ligadas a
  aceleração/rota (ex.: bRequestedMoveUseAcceleration, bUseAccelerationForPaths) e seus valores.
Fase 2 (--execute): liga a melhor opção, manda a rota do jogo até o recurso mais próximo,
  acompanha 12 s (distância, aceleração, velocidade imposta) e RESTAURA o valor original.
Deixe o mouse FORA da janela do jogo. Salva native_analysis/path_accel_test.json.
"""
import argparse, ctypes, json, math, struct, sys, time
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

KEYS = ('accel', 'requestedmove', 'forpath', 'pathfollow', 'navwalking', 'usecontrollerdesired', 'orientrotation')


def disable_quick_edit():
    k = ctypes.windll.kernel32
    h = k.GetStdHandle(-10); mode = ctypes.c_uint32()
    if k.GetConsoleMode(h, ctypes.byref(mode)):
        k.SetConsoleMode(h, (mode.value & ~0x40) | 0x80)


def bool_props(reader):
    """Opções booleanas do componente de movimento (incluindo dentro de structs), com byte/máscara."""
    out = []
    with reader.process(8388608) as process:
        pawn = observe_player(process, reader.roots)['roles']['player']['address']
        registry = ObjectRegistry(process, reader.roots)
        schema = ReflectionSchema(registry, max_bytes=2097152)
        cmc, = struct.unpack('<Q', process.read(pawn + 968, 8))
        obj = registry.object(cmc)

        def walk(class_addr, base_offset, prefix, depth):
            seen = set(); cur = class_addr
            while cur and cur not in seen and len(seen) < 24:
                seen.add(cur)
                if depth == 0:
                    info = registry.class_info(cur); size = info['size']; first = struct.unpack_from('<Q', info['raw'], 80)[0]; nxt = info['parent']
                else:
                    raw = process.read(cur, 96); size = struct.unpack_from('<i', raw, 88)[0]; first = struct.unpack_from('<Q', raw, 80)[0]; nxt = 0
                for f in schema.own_fields(cur, size, first):
                    name = prefix + f.name
                    if f.kind == 'BoolProperty' and any(k in f.name.lower() for k in KEYS):
                        raw = process.read(f.address, 0xa0)
                        # FBoolProperty: FieldSize, ByteOffset, ByteMask, FieldMask logo após o FProperty.
                        # Procura o padrão (1, offset<8, máscara de 1 bit, mesma máscara) a partir de 0x60.
                        field_size = byte_offset = byte_mask = field_mask = 0
                        for at in range(0x60, 0x9c):
                            fs, bo, bm, fm = raw[at:at + 4]
                            if fs == 1 and bo < 8 and bm and not (bm & (bm - 1)) and fm == bm:
                                field_size, byte_offset, byte_mask, field_mask = fs, bo, bm, fm
                                break
                        layout_at = at if byte_mask else None
                        offset = base_offset + f.offset + byte_offset
                        value = process.read(cmc + offset, 1)[0]
                        out.append({'name': name, 'offset': offset, 'mask': byte_mask, 'field_size': field_size,
                                    'field_mask': field_mask, 'value': int(bool(value & byte_mask)) if byte_mask else None,
                                    'layout_at': layout_at, 'raw_tail': raw[0x60:0xa0].hex()})
                    elif f.kind == 'StructProperty' and depth == 0 and 'nav' in f.name.lower():
                        inner, = struct.unpack('<Q', process.read(f.address + 112, 8))
                        if inner: walk(inner, base_offset + f.offset, name + '.', 1)
                cur = nxt
        walk(obj['class_address'], 0, '', 0)
    return cmc, out


def main():
    disable_quick_edit()
    ap = argparse.ArgumentParser(); ap.add_argument('--execute', action='store_true'); a = ap.parse_args()
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window)
    cmc, props = bool_props(reader)
    print('Opções encontradas no componente de movimento:')
    for p in props: print(f"   {p['name']}: {p['value']}  (byte {p['offset']:#x}, máscara {p['mask']:#x}, tamanho {p['field_size']})")
    result = {'props': props}
    out = BASE / 'native_analysis' / 'path_accel_test.json'
    pref = [p for p in props if p['name'].endswith('bUseAccelerationForPaths')] + \
           [p for p in props if p['name'].endswith('bRequestedMoveUseAcceleration')]
    choice = next((p for p in pref if p['field_size'] == 1 and p['mask'] in (1, 2, 4, 8, 16, 32, 64, 128)), None)
    result['choice'] = choice
    print('Opção escolhida:', choice and choice['name'])
    if not a.execute or choice is None:
        out.write_text(json.dumps(result, indent=1), 'utf-8'); print('Salvo em', out); return
    transport = MacroTransport(reader)
    with reader.process(2097152) as process:
        start = observe_flight_state(process, reader.roots, with_position=True)['position']['position']
    rows = [r for r in reader.gather_sources().get('targets', ()) if r.get('position', {}).get('position_observed')]
    goal = tuple(min(rows, key=lambda r: math.dist(r['position']['position'], start))['position']['position'])
    print('Destino a', round(math.dist(start[:2], goal[:2])), '— deixe o MOUSE FORA DO JOGO.')
    time.sleep(2)
    flag = (choice['offset'], choice['mask'], 1)
    samples = []
    try:
        reply = transport.auto_move(transport.snapshot(), goal, execute=True, flag=flag)
        print('Enviado:', reply.get('auto_move_dispatched'), '| opção antes/depois:', reply.get('flag_before'), '->', reply.get('flag_after'))
        end = time.monotonic() + 12
        while time.monotonic() < end:
            with reader.process(2097152) as process:
                p = observe_flight_state(process, reader.roots, with_position=True)['position']['position']
                acc = struct.unpack('<dd', process.read(cmc + 0x318, 16)); req = process.read(cmc + 0x590, 1)[0]
            d = math.dist(p[:2], goal[:2]); samples.append({'dist': round(d), 'acc': round(math.hypot(*acc)), 'req': req})
            print(f'   distância={d:.0f}  aceleração={math.hypot(*acc):.0f}  velocidade_imposta={req}')
            time.sleep(0.5)
    finally:
        with reader.process(2097152) as process:
            here = observe_flight_state(process, reader.roots, with_position=True)['position']['position']
        restore = transport.auto_move(transport.snapshot(), tuple(here), execute=True,
                                      flag=(choice['offset'], choice['mask'], choice['value']), flag_only=True)
        print('Opção restaurada para', choice['value'], ':', restore.get('flag_after'))
        result['samples'] = samples
        out.write_text(json.dumps(result, indent=1), 'utf-8'); print('Salvo em', out)


if __name__ == '__main__':
    main()
