"""Teste: inclina SO a camera (Camera_RotateY), sem andar. Mede o pitch real em PlayerCameraManager+0x3F8.
Salva native_analysis/pitch_test.json."""
import json, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window, send
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.player_nav import PlayerNavigator

def main():
    out = BASE / 'native_analysis' / 'pitch_test.json'; log = {}
    print('Teste de PITCH: so a camera vai inclinar (para cima e depois volta). O personagem nao anda.')
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window)

    import ctypes, struct
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x0008 | 0x0010 | 0x0020, False, pid)   # VM_OPERATION|VM_READ|VM_WRITE
    if not h: raise SystemExit('Sem acesso de escrita ao processo (rode como administrador).')
    def rd(addr, n):
        buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
        if not k.ReadProcessMemory(ctypes.c_void_p(h), ctypes.c_void_p(addr), buf, n, ctypes.byref(got)): raise OSError('leitura falhou')
        return buf.raw
    def wr(addr, data):
        got = ctypes.c_size_t()
        if not k.WriteProcessMemory(ctypes.c_void_p(h), ctypes.c_void_p(addr), data, len(data), ctypes.byref(got)): raise OSError('escrita falhou')
    with reader.process(1048576) as pr: image_base = pr.base
    obj = struct.unpack('<Q', rd(image_base + 0xEFCC008, 8))[0]
    flag = obj + 0x240
    input('1) Pressione ENTER e em 5s deixe o MOUSE PARADO EM CIMA do jogo (copio o estado "mouse dentro")...')
    for i in range(5, 0, -1): print(i, '...', flush=True); time.sleep(1)
    dentro = rd(flag, 0x40)
    input('2) Agora deixe o MOUSE AQUI NO CONSOLE e pressione ENTER (o teste roda com o mouse fora)...')
    original = rd(flag, 0x40)
    log['estado_dentro'] = dentro.hex(); log['estado_fora'] = original.hex()
    print('Estado dentro:', dentro[:2].hex(), dentro[0x30:0x40].hex(), '| fora:', original[:2].hex(), original[0x30:0x40].hex())
    if dentro[0] != 1 or original[0] != 0: print('AVISO: marcacao nao mudou como esperado; o mouse estava no lugar certo?')
    import probe_axis_pulse; orig = probe_axis_pulse.send
    def send_hover(*a, **kw):
        wr(flag, dentro)
        return orig(*a, **kw)
    log['modo'] = 'mouse_fora_com_estado_0x240_0x280_copiado'
    nav = PlayerNavigator(MacroTransport(reader), reader, window, send_axis=send_hover); send = send_hover
    try:
        log['pitch_inicio'] = round(nav.pitch(), 2); print('Pitch inicial:', log['pitch_inicio'])
        for ax in ('Camera_RotateX','Camera_RotateY'):
            b = reader.bindings(ax); res = []
            for v in (1.0,1.0,1.0,0.0):
                res.append(send(reader, window, reader.base, nav.axis_dll, b, ax, v, True))
            send(reader, window, reader.base, nav.axis_dll, b, ax, 0.0, True, stop=True)
            log['envio_'+ax] = {'resultado': res[0], 'pitch': round(nav.pitch(),2), 'yaw': round(nav.yaw(),2)}
            print(ax, json.dumps({k:res[0].get(k) for k in ('probe_result','axis_binding_validated','axis_callback_calls','axis_dispatched','failure_stage')} if isinstance(res[0],dict) else res[0], default=str), 'pitch', log['envio_'+ax]['pitch'], 'yaw', log['envio_'+ax]['yaw'])
        nav.calibrate_pitch(); log['graus_por_envio'] = nav.pitch_per_send
        for alvo in (40.0, 0.0):
            err = nav.set_pitch(alvo); time.sleep(0.3)
            log['alvo_%d' % alvo] = {'erro': round(err, 2), 'pitch': round(nav.pitch(), 2)}
            print('Alvo', alvo, '-> pitch', log['alvo_%d' % alvo]['pitch']); time.sleep(1.5)
    except Exception as exc:
        log['erro'] = str(exc); print('Erro:', exc)
    finally:
        try:
            log['flag_lida_no_fim'] = rd(flag, 0x40).hex(); wr(flag, original); log['flag_restaurada'] = rd(flag, 0x40).hex()
            print('Marcacao no fim:', log['flag_lida_no_fim'], '-> restaurada para', log['flag_restaurada'])
        except Exception as exc: print('Falha ao restaurar:', exc)
        out.write_text(json.dumps(log, indent=1, default=str), 'utf-8'); print('Salvo em', out)

if __name__ == '__main__':
    main()
