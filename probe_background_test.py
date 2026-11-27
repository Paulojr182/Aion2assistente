"""Quais ações funcionam com o MOUSE FORA da janela do jogo (segundo plano)?

Deixe o mouse parado em cima DESTA janela preta durante todo o teste (não passe pelo jogo).
Testa: 1) corrida automática, 2) giro de câmera, 3) movimento direto (AddMovementInput).
Mede deslocamento, ângulo da câmera e ângulo do personagem. Salva native_analysis/background_test.json.
"""
import ctypes, json, math, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from probe_axis_pulse import find_window, send
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.player_nav import PlayerNavigator, wrap
from aion.native_player import ObjectRegistry
from aion.reflection_fields import ReflectionSchema


class Point(ctypes.Structure):
    _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]


def cursor_in_game(window):
    p = Point(); ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
    return ctypes.windll.user32.WindowFromPoint(p) == window or ctypes.windll.user32.GetAncestor(
        ctypes.windll.user32.WindowFromPoint(p), 2) == window


def main():
    pid = find_pid(); window = find_window(pid)
    reader = MacroReader(BASE, pid, window)
    transport = MacroTransport(reader)
    nav = PlayerNavigator(transport, reader, window, send_axis=send)
    pawn = nav.rot['frame_objects']['pawn']['address']
    with reader.process(4194304) as process:
        registry = ObjectRegistry(process, reader.roots)
        schema = ReflectionSchema(registry, max_bytes=2097152)
        pawn_obj = registry.object(pawn)
        root_field = schema.field(pawn_obj, 'Actor', 'RootComponent')
        root, = struct.unpack('<Q', process.read(pawn + root_field.offset, 8))
        rot_field = schema.field(registry.object(root), 'SceneComponent', 'RelativeRotation')

    def actor_yaw():
        with reader.process(1048576) as process:
            return struct.unpack('<ddd', process.read(root + rot_field.offset, 24))[1]

    def state():
        return nav.position(), nav.yaw(), actor_yaw()

    results = {}
    print('>>> Deixe o mouse em cima DESTA janela e não mexa. Começando em 3 s...')
    time.sleep(3)
    results['cursor_no_jogo_no_inicio'] = cursor_in_game(window)
    print('Cursor sobre o jogo?', results['cursor_no_jogo_no_inicio'])

    # 1) corrida automática
    p0, c0, a0 = state()
    transport.autorun_toggle(transport.snapshot(), execute=True); time.sleep(2.0)
    p1, c1, a1 = state()
    time.sleep(0.2); transport.autorun_toggle(transport.snapshot(), execute=True); time.sleep(1.0)
    results['1_corrida_automatica'] = {'andou': round(math.dist(p0[:2], p1[:2]))}
    print('1) Corrida automática - andou:', results['1_corrida_automatica']['andou'])

    # 2) giro de câmera
    _, c0, _ = state()
    nav.rotate(20, 1.0); time.sleep(0.3)
    _, c1, _ = state()
    results['2_giro_camera'] = {'girou_graus': round(wrap(c1 - c0), 1)}
    print('2) Giro de câmera - girou (graus):', results['2_giro_camera']['girou_graus'])

    # 3) movimento direto, 90 graus ao lado da câmera
    p0, c0, a0 = state()
    side = math.radians(c0 + 90.0)
    direction = (math.cos(side), math.sin(side), 0.0)
    try:
        transport.movement_pulse(transport.snapshot(), direction, duration_ms=1500, execute=True)
        time.sleep(0.2)
        p1, c1, a1 = state()
        moved_heading = math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0]))
        results['3_movimento_direto'] = {
            'andou': round(math.dist(p0[:2], p1[:2])), 'direcao_pedida': round(c0 + 90.0) % 360,
            'direcao_real': round(moved_heading) % 360,
            'personagem_antes': round(a0) % 360, 'personagem_depois': round(a1) % 360,
            'personagem_virou_para_o_movimento': abs(wrap(a1 - moved_heading)) < 25}
    except Exception as exc:
        results['3_movimento_direto'] = {'erro': str(exc)}
    print('3) Movimento direto:', results['3_movimento_direto'])
    results['cursor_no_jogo_no_fim'] = cursor_in_game(window)
    out = BASE / 'native_analysis' / 'background_test.json'
    out.write_text(json.dumps(results, indent=1), 'utf-8')
    print('Salvo em', out)


if __name__ == '__main__':
    main()
