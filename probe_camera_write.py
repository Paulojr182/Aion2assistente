"""Teste: girar a camera SEM mouse gravando o yaw (double) em cada candidato achado em camera_source.json.
Para cada candidato: grava yaw atual+90 por 0.5s, ve se a camera (PCM+0x400) adota e mantem o valor.
Se manter: liga a corrida 1s e mede o rumo. Salva native_analysis/camera_write_test.json."""
import ctypes, json, math, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.native_player import ObjectRegistry
from aion.reflection_fields import ReflectionSchema

def wrap(d): return (d + 180) % 360 - 180

def main():
    out = BASE / 'native_analysis' / 'camera_write_test.json'; log = {'candidatos': []}
    print('Teste de GIRO DA CAMERA sem mouse (grava o angulo). Deixe o MOUSE FORA do jogo. Melhor estar VOANDO.')
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window); tr = MacroTransport(reader)
    b = reader.bindings('Move_Forward')['frame_objects']
    with reader.process(4194304) as p:
        reg = ObjectRegistry(p, reader.roots)
        sch = ReflectionSchema(reg, max_bytes=2097152); ctl = reg.object(b['controller']['address'])
        cr = ctl['address'] + sch.field(ctl, 'Controller', 'ControlRotation').offset
        cm = sch.linked(reg.object(b['controller']['address']), 'PlayerController', 'PlayerCameraManager')['address']
        obj = struct.unpack('<Q', p.read(cm + 0x1c0, 8))[0]
    k = ctypes.windll.kernel32; k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x0008 | 0x0010 | 0x0020, False, pid)
    if not h: raise SystemExit('Sem acesso (rode como administrador).')
    def rd(a):
        buf = ctypes.create_string_buffer(8); g = ctypes.c_size_t()
        if not k.ReadProcessMemory(ctypes.c_void_p(h), ctypes.c_void_p(a), buf, 8, ctypes.byref(g)): raise OSError('leitura')
        return struct.unpack('<d', buf.raw)[0]
    def wr(a, v):
        g = ctypes.c_size_t()
        if not k.WriteProcessMemory(ctypes.c_void_p(h), ctypes.c_void_p(a), struct.pack('<d', v), 8, ctypes.byref(g)): raise OSError('escrita')
    def pos(): return tuple(reader.flight_state()['position']['position'])
    cands = [('ControlRotation.Yaw', cr + 8)]
    print('ControlRotation agora (pitch, yaw):', round(rd(cr), 2), round(rd(cr + 8), 2), '| camera yaw:', round(rd(cm + 0x400), 2))
    input('Deixe o MOUSE AQUI NO CONSOLE e pressione ENTER...')
    for name, addr in cands:
        before = rd(cm + 0x400); alvo = wrap(before + 90); antes_campo = rd(addr)
        t = time.time()
        while time.time() - t < 0.5:
            wr(addr, alvo); time.sleep(0.01)
        time.sleep(0.3)
        depois = rd(cm + 0x400)
        row = {'campo': name, 'yaw_antes': round(before, 2), 'alvo': round(alvo, 2), 'yaw_camera_0.3s_depois': round(depois, 2),
               'campo_depois': round(rd(addr), 2), 'adotou': abs(wrap(depois - alvo)) < 3}
        if row['adotou']:
            try:
                a = pos(); tr.autorun_toggle(tr.snapshot()); time.sleep(1.0); tr.autorun_toggle(tr.snapshot()); time.sleep(0.4); c = pos()
                rumo = math.degrees(math.atan2(c[1] - a[1], c[0] - a[0]))
                row['rumo_corrida'] = round(rumo, 1); row['andou'] = round(math.dist(a[:2], c[:2]))
            except Exception as exc: row['corrida_erro'] = str(exc)
        else:
            try: wr(addr, antes_campo)
            except Exception: pass
        log['candidatos'].append(row); print(row, flush=True)
        time.sleep(1.2)
    out.write_text(json.dumps(log, indent=1), 'utf-8'); print('Salvo em', out)

if __name__ == '__main__':
    main()
