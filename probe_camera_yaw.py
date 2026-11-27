"""Somente leitura: acha o campo do ângulo real da câmera.

Durante 15 s, gire a câmera com o mouse DEVAGAR, uma volta completa para a esquerda.
Grava o controlador e o PlayerCameraManager. Salva native_analysis/camera_yaw.json.
Nenhuma ação é enviada ao jogo.
"""
import json, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry
from aion.reflection_fields import ReflectionSchema

OUT = BASE / 'native_analysis' / 'camera_yaw.json'

reader = MacroReader(BASE, find_pid(), None)
bindings = reader.bindings('Camera_RotateX')
ctrl = bindings['frame_objects']['controller']['address']
pawn = bindings['frame_objects']['pawn']['address']
with reader.process(4194304) as process:
    registry = ObjectRegistry(process, reader.roots)
    schema = ReflectionSchema(registry, max_bytes=2097152)
    controller = registry.object(ctrl)
    cam = schema.linked(controller, 'PlayerController', 'PlayerCameraManager')
    cam_addr = cam['address'] if cam else 0
    cam_size = min(cam['class_size'], 0x4000) if cam else 0
    ctrl_size = min(controller['class_size'], 0x2000)
    root_field = schema.field(registry.object(pawn), 'Actor', 'RootComponent')
    root, = struct.unpack('<Q', process.read(pawn + root_field.offset, 8))
print('Controlador', hex(ctrl), 'câmera', hex(cam_addr), 'tamanho', hex(cam_size))
print('>>> GIRE A CÂMERA COM O MOUSE DEVAGAR, UMA VOLTA COMPLETA PARA A ESQUERDA (15 s)...')
samples = []
end = time.monotonic() + 15
while time.monotonic() < end:
    with reader.process(4194304) as process:
        s = {'t': round(time.monotonic(), 2), 'ctrl': process.read(ctrl, ctrl_size).hex()}
        if cam_addr: s['cam'] = process.read(cam_addr, cam_size).hex()
        if root: s['root'] = process.read(root, 0x300).hex()
    samples.append(s)
    time.sleep(0.2)
OUT.write_text(json.dumps({'samples': samples}), 'utf-8')
print('Amostras:', len(samples), '| Salvo em', OUT)
