"""Teste de girar a câmera/personagem pela ação interna Camera_RotateX (sem mouse).

  python probe_turn.py            -> só valida (não gira)
  python probe_turn.py --execute  -> gira para um lado por 0,3 s, depois para o outro, medindo o ângulo
Salva native_analysis/turn_test.json.
"""
import argparse, json, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window, send
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry
from aion.reflection_fields import ReflectionSchema


def yaw(reader, controller_address):
    with reader.process(4194304) as process:
        registry = ObjectRegistry(process, reader.roots)
        schema = ReflectionSchema(registry, max_bytes=2097152)
        controller = registry.object(controller_address)
        field = schema.field(controller, 'Controller', 'ControlRotation')
        pitch, yaw_, roll = struct.unpack('<ddd', process.read(controller['address'] + field.offset, 24))
        return round(yaw_, 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args()
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window)
    bindings = reader.bindings('Camera_RotateX')
    artifact = reader.load('native/probe_build.json')['artifacts']['axis_pulse']
    ctrl = bindings['frame_objects']['controller']['address']
    rows = {'yaw_start': yaw(reader, ctrl)}
    print('Ângulo inicial:', rows['yaw_start'])
    v = send(reader, window, BASE, artifact, bindings, 'Camera_RotateX', 0.0, False)
    print('Validação:', {k: v.get(k) for k in ('probe_result', 'axis_binding_validated', 'failure_stage')})
    rows['validation'] = v
    if a.execute and v['probe_result'] == 0:
        for value in (1.0, -1.0):
            end = time.monotonic() + 0.3
            n = 0
            while time.monotonic() < end:
                send(reader, window, BASE, artifact, bindings, 'Camera_RotateX', value, True); n += 1
                time.sleep(0.02)
            send(reader, window, BASE, artifact, bindings, 'Camera_RotateX', 0.0, True)
            send(reader, window, BASE, artifact, bindings, 'Camera_RotateX', 0.0, True, stop=True)
            time.sleep(0.3)
            rows[f'yaw_after_{value:+.0f}'] = yaw(reader, ctrl)
            rows[f'sends_{value:+.0f}'] = n
            print(f'Após girar {value:+.0f} ({n} envios): ângulo', rows[f'yaw_after_{value:+.0f}'])
    out = BASE / 'native_analysis' / 'turn_test.json'
    out.write_text(json.dumps(rows, indent=1, default=str), 'utf-8')
    print('Salvo em', out)


if __name__ == '__main__':
    main()
