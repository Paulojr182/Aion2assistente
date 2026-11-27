"""Marca o destino no mapa do jogo (tecla M) e deixa o próprio jogo levar o personagem.

O mapa do AION 2 abre centrado no personagem. Na escala padrão, cada pixel vale
~181 unidades do mundo numa janela de 1440 px de altura (proporcional à altura).
O destino é projetado a partir da posição do personagem, recebe um clique direito
e o marcador azul da rota é conferido antes de fechar o mapa.
"""
import math
import time

from .visual_map_navigation import RouteMarkerUnconfirmed, VisualMapNavigation

UNITS_PER_PIXEL_1440 = 181.0
MAP_SCAN = 0x32      # M
ESCAPE_SCAN = 0x01


def project(goal, player, size, units_per_pixel, margin):
    """Ponto (x, y) na janela; destinos fora da tela são trazidos para a borda na mesma direção."""
    width, height = size
    cx, cy = width / 2, height / 2
    dx = (goal[0] - player[0]) / units_per_pixel
    dy = (goal[1] - player[1]) / units_per_pixel
    left, top, right, bottom = margin, margin, width - margin, height - margin
    factor = 1.0
    for delta, low, high, centre in ((dx, left, right, cx), (dy, top, bottom, cy)):
        if delta > 0 and centre + delta > high:
            factor = min(factor, (high - centre) / delta)
        elif delta < 0 and centre + delta < low:
            factor = min(factor, (low - centre) / delta)
    return round(cx + dx * factor), round(cy + dy * factor), factor < 1.0


class CenteredMapMarker:
    def __init__(self, hwnd, position, *, log=lambda message: None, units_per_pixel=None):
        from ctypes import windll
        self.hwnd = hwnd
        self.position = position
        self.log = log
        self.units_override = units_per_pixel
        self.user32 = windll.user32

    # --- janela ----------------------------------------------------------------------------
    def _client(self):
        from ctypes import byref
        from ctypes.wintypes import POINT, RECT
        rect, origin = RECT(), POINT()
        if not (self.user32.GetClientRect(self.hwnd, byref(rect)) and self.user32.ClientToScreen(self.hwnd, byref(origin))):
            raise RuntimeError('Não foi possível localizar a janela do jogo.')
        return origin.x, origin.y, rect.right, rect.bottom

    def foreground(self):
        return self.user32.GetForegroundWindow() == self.hwnd

    def bring_front(self):
        if self.foreground():
            return True
        # Alt solto libera o SetForegroundWindow para processos em segundo plano.
        self.user32.keybd_event(0x12, 0, 0, 0)
        self.user32.keybd_event(0x12, 0, 2, 0)
        self.user32.SetForegroundWindow(self.hwnd)
        for _ in range(10):
            time.sleep(0.05)
            if self.foreground():
                return True
        return False

    def prime_mouse(self):
        """O jogo só aceita teclas com o mouse em cima da janela e movendo (flag 'mouse sobre o jogo')."""
        import ctypes
        left, top, width, height = self._client()
        self.user32.SetCursorPos(left + width // 2, top + height // 2)

        class MI(ctypes.Structure):
            _fields_ = [('dx', ctypes.c_long), ('dy', ctypes.c_long), ('mouseData', ctypes.c_ulong),
                        ('dwFlags', ctypes.c_ulong), ('time', ctypes.c_ulong), ('extra', ctypes.c_size_t)]

        class MINPUT(ctypes.Structure):
            _fields_ = [('type', ctypes.c_ulong), ('mi', MI)]
        for _ in range(4):
            for d in (2, -2):
                move = MINPUT(0, MI(d, 0, 0, 0x0001, 0, 0))
                self.user32.SendInput(1, ctypes.byref(move), ctypes.sizeof(MINPUT))
                time.sleep(0.03)

    VK = {MAP_SCAN: 0x4D, ESCAPE_SCAN: 0x1B}

    def key(self, scan):
        from ctypes import byref, sizeof
        from .auto_relog import INPUT, KI
        self.prime_mouse()
        vk = self.VK.get(scan, 0)
        down, up = INPUT(type=1), INPUT(type=1)
        down.ki = KI(vk, scan, 0x0000, 0, 0)
        up.ki = KI(vk, scan, 0x0002, 0, 0)
        self.user32.SendInput(1, byref(down), sizeof(INPUT))
        time.sleep(0.10)
        self.user32.SendInput(1, byref(up), sizeof(INPUT))

    def right_click(self, x, y):
        self.user32.SetCursorPos(x, y)
        time.sleep(0.05)
        self.user32.mouse_event(0x0008, 0, 0, 0, 0)
        time.sleep(0.04)
        self.user32.mouse_event(0x0010, 0, 0, 0, 0)

    def capture(self):
        from PIL import ImageGrab
        left, top, width, height = self._client()
        return ImageGrab.grab((left, top, left + width, top + height), all_screens=True)

    @staticmethod
    def screen_changed(before, after):
        from PIL import ImageChops, ImageStat
        small = (160, 90)
        diff = ImageChops.difference(before.convert('L').resize(small), after.convert('L').resize(small))
        return ImageStat.Stat(diff).mean[0] > 18

    # --- marcação ----------------------------------------------------------------------------
    def mark(self, goal):
        self.log('Trazendo o jogo para a frente e abrindo o mapa (M)...')
        if not self.bring_front():
            raise RuntimeError('O Windows não deixou trazer o jogo para a frente para marcar o mapa.')
        left, top, width, height = self._client()
        units = self.units_override or UNITS_PER_PIXEL_1440 * 1440.0 / max(1, height)
        player = tuple(self.position())
        x, y, clamped = project(goal, player, (width, height), units, margin=round(height * 0.14))
        closed = self.capture()
        self.key(MAP_SCAN)
        time.sleep(0.9)   # animação de abertura do mapa
        if not self.screen_changed(closed, self.capture()):
            self.log('O mapa não abriu com a primeira tecla M; tentando de novo.')
            self.key(MAP_SCAN)
            time.sleep(0.9)
            if not self.screen_changed(closed, self.capture()):
                raise RuntimeError('o jogo não abriu o mapa com a tecla M (confira a tecla do mapa no jogo)')
        try:
            if not self.foreground():
                raise RuntimeError('O jogo perdeu o foco durante a marcação.')
            before = self.capture()
            baseline = VisualMapNavigation.route_glow(before, (x, y))
            self.right_click(left + x, top + y)
            confirmed = False
            for _ in range(12):
                time.sleep(0.12)
                after = self.capture()
                if (VisualMapNavigation.route_glow(after, (x, y)) >= max(55, baseline + 45)
                        or VisualMapNavigation.route_marker(after, (x, y))):
                    confirmed = True
                    break
        finally:
            self.key(ESCAPE_SCAN)
            time.sleep(0.2)
        distance = math.dist(goal[:2], player[:2]) / 100
        if not confirmed:
            # o clique foi feito; o personagem pode estar andando mesmo sem detectarmos o marcador
            self.log(f'Destino marcado no mapa ({distance:.0f} m), marcador azul não confirmado na imagem.')
        else:
            self.log(f'Destino marcado no mapa ({distance:.0f} m)' + (' — parte do caminho, longe demais para a tela.' if clamped else '.'))
        return {'point': (x, y), 'confirmed': confirmed, 'partial': clamped}


__all__ = ['CenteredMapMarker', 'project', 'RouteMarkerUnconfirmed']


def _never_aerial(self, world):
    return False


CenteredMapMarker.is_aerial_odyle = _never_aerial
