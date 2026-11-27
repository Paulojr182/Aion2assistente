"""Diagnostico: qual mouse simulado o jogo reconhece? Le a marcacao 'mouse em cima' (obj global +0x240)
enquanto testa: 0) mouse fora, 1) SetCursorPos, 2) SendInput relativo, 3) SendInput absoluto,
4) mouse_event, 5) SetForegroundWindow+SendInput, 6) VOCE move o mouse de verdade. Nao gira nem move o personagem."""
import ctypes, json, struct, sys, time
from ctypes import wintypes
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from aion.macro_reader import MacroReader

u = ctypes.windll.user32
u.WindowFromPoint.restype = ctypes.c_void_p; u.WindowFromPoint.argtypes = [wintypes.POINT]
u.GetAncestor.restype = ctypes.c_void_p; u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
class MI(ctypes.Structure):
    _fields_ = [('dx', ctypes.c_long), ('dy', ctypes.c_long), ('mouseData', ctypes.c_ulong),
                ('dwFlags', ctypes.c_ulong), ('time', ctypes.c_ulong), ('extra', ctypes.c_size_t)]
class INPUT(ctypes.Structure):
    _fields_ = [('type', ctypes.c_ulong), ('mi', MI)]
def send(dx, dy, flags):
    i = INPUT(0, MI(dx, dy, 0, flags, 0, 0)); return u.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))

def main():
    pid = find_pid(); game = find_window(pid); reader = MacroReader(BASE, pid, game)
    def flag():
        with reader.process(1048576) as p:
            obj = struct.unpack('<Q', p.read(p.base + 0xEFCC008, 8))[0]
            return p.read(obj + 0x240, 1)[0]
    rc = wintypes.RECT(); u.GetClientRect(game, ctypes.byref(rc)); spot = None
    for fy in (0.5, 0.35, 0.65, 0.2, 0.8):
        for fx in (0.5, 0.3, 0.7, 0.15, 0.85):
            pt = wintypes.POINT(int(rc.right * fx), int(rc.bottom * fy)); u.ClientToScreen(game, ctypes.byref(pt))
            h = u.WindowFromPoint(pt)
            if h and u.GetAncestor(h, 2) == game: spot = pt; break
        if spot: break
    print('Ponto livre do jogo:', (spot.x, spot.y) if spot else None)
    sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    old = wintypes.POINT(); u.GetCursorPos(ctypes.byref(old)); res = {}
    def run(name, action):
        u.SetCursorPos(old.x, old.y); time.sleep(0.6)
        vals = []
        for _ in range(15):
            action(); time.sleep(0.1); vals.append(flag())
        res[name] = vals; print(f'{name:28s}', 'RECONHECEU' if 1 in vals else 'nao', vals, flush=True)
    input('Deixe o MOUSE AQUI NO CONSOLE (nao mexa) e ENTER. O cursor vai pular sozinho para o jogo varias vezes...')
    run('0_mouse_fora', lambda: None)
    run('1_SetCursorPos', lambda: u.SetCursorPos(spot.x, spot.y))
    run('2_SendInput_relativo', lambda: (u.SetCursorPos(spot.x, spot.y), send(1, 0, 1), send(-1, 0, 1)))
    ax, ay = int(spot.x * 65535 / (sw - 1)), int(spot.y * 65535 / (sh - 1))
    run('3_SendInput_absoluto', lambda: (send(ax + 30, ay, 0x8001), send(ax, ay, 0x8001)))
    run('4_mouse_event', lambda: (u.SetCursorPos(spot.x, spot.y), u.mouse_event(1, 2, 0, 0, 0), u.mouse_event(1, -2, 0, 0, 0)))
    run('5_foreground+SendInput', lambda: (u.SetForegroundWindow(game), u.SetCursorPos(spot.x, spot.y), send(1, 0, 1), send(-1, 0, 1)))
    u.SetCursorPos(old.x, old.y)
    input('6) Agora VOCE: pressione ENTER e em seguida MEXA o mouse de verdade em cima do jogo por 2 s...')
    vals = []
    for _ in range(20): time.sleep(0.1); vals.append(flag())
    res['6_mouse_real'] = vals; print('6_mouse_real                ', 'RECONHECEU' if 1 in vals else 'nao', vals)
    (BASE / 'native_analysis' / 'mouse_flag_test.json').write_text(json.dumps(res), 'utf-8'); print('Salvo em native_analysis/mouse_flag_test.json')

if __name__ == '__main__':
    main()
