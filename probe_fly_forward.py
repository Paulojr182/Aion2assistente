"""Teste: AVANCAR no voo pela corrida automatica do jogo Move_AutoForward (liga 2s e desliga), com o mouse FORA do jogo.
Rodada A: sem escrever nada. Rodada B: regrava o estado 'mouse dentro' (obj global +0x240..+0x280) e restaura no fim.
Salva native_analysis/fly_forward_test.json."""
import ctypes, json, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.native_flight import observe_flight_state

HOLD = 2.0

def main():
    out = BASE / 'native_analysis' / 'fly_forward_test.json'; log = {}
    print('Teste de AVANCAR no voo (corrida automatica). Observe se ele VOA com animacao ou DESLIZA.')
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window); tr = MacroTransport(reader)
    k = ctypes.windll.kernel32; k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x0008 | 0x0010 | 0x0020, False, pid)
    if not h: raise SystemExit('Sem acesso ao processo (rode como administrador).')
    def rd(a, n):
        b = ctypes.create_string_buffer(n); g = ctypes.c_size_t()
        if not k.ReadProcessMemory(ctypes.c_void_p(h), ctypes.c_void_p(a), b, n, ctypes.byref(g)): raise OSError('leitura falhou')
        return b.raw
    def wr(a, d):
        g = ctypes.c_size_t()
        if not k.WriteProcessMemory(ctypes.c_void_p(h), ctypes.c_void_p(a), d, len(d), ctypes.byref(g)): raise OSError('escrita falhou')
    def state():
        with reader.process(16777216) as p:
            st = observe_flight_state(p, reader.roots, with_position=True)
        return st['movement'].get('MovementMode'), tuple(round(v, 1) for v in st['position']['position'])
    with reader.process(1048576) as pr: image_base = pr.base
    flag = struct.unpack('<Q', rd(image_base + 0xEFCC008, 8))[0] + 0x240
    input('1) Pressione ENTER e em 5s deixe o MOUSE PARADO EM CIMA do jogo (copio o estado "mouse dentro")...')
    for i in range(5, 0, -1): print(i, '...', flush=True); time.sleep(1)
    dentro = rd(flag, 0x40)
    input('2) Agora deixe o MOUSE AQUI NO CONSOLE e pressione ENTER (tudo roda com o mouse fora)...')
    original = rd(flag, 0x40)
    m, z = state()
    if m != 5:
        print('Personagem no chao (modo', m, '). Decolando com a acao do jogo (Move_Fly)...', flush=True)
        tr.flight_takeoff(tr.snapshot())
        for _ in range(30):
            time.sleep(0.2); m, z = state()
            if m == 5: break
        if m == 5: tr.button_action(tr.snapshot(), 'Move_FlyUp'); time.sleep(0.8); tr.button_action(tr.snapshot(), 'Move_FlyUp', release=True)
        time.sleep(1.5); m, z = state()
        if m != 5: raise SystemExit('Nao entrou em voo (modo %s). Teste cancelado.' % m)
        print('Voando em', z, flush=True)
    try:
        for rodada, escrever in (('A_sem_escrita', False), ('B_estado_mouse_dentro', True)):
            m0, z0 = state()
            if m0 != 5: print('Perdeu o voo (modo', m0, '). Parando.'); break
            if escrever: wr(flag, dentro)
            print(rodada, ': corrida automatica LIGADA por', HOLD, 's', flush=True)
            r1 = tr.autorun_toggle(tr.snapshot())
            t = time.time()
            while time.time() - t < HOLD:
                if escrever: wr(flag, dentro)
                time.sleep(0.05)
            r2 = tr.autorun_toggle(tr.snapshot())
            time.sleep(0.4); m1, z1 = state()
            if escrever: wr(flag, original)
            import math
            log[rodada] = {'modo_antes': m0, 'pos_antes': z0, 'pos_depois': z1, 'horizontal': round(math.dist(z0[:2], z1[:2]), 1), 'modo_depois': m1,
                           'enviado': r1.get('autorun_dispatched'), 'solto': r2.get('autorun_dispatched')}
            print(rodada, '-> andou na horizontal', log[rodada]['horizontal'], '| modo', m1, flush=True)
            input('Viu VOANDO com animacao, DESLIZANDO ou PARADO? (anote) ENTER para continuar...')
    except Exception as exc:
        log['erro'] = str(exc); print('Erro:', exc)
    finally:
        try: wr(flag, original); log['restaurado'] = rd(flag, 0x40) == original
        except Exception as exc: print('Falha ao restaurar:', exc)
        out.write_text(json.dumps(log, indent=1, default=str), 'utf-8'); print('Salvo em', out)

if __name__ == '__main__':
    main()
