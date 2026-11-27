"""Foreground right-click routing on a calibrated world map."""
import json
import math
from pathlib import Path
import time

from .map_calibration import MapCalibration


class RouteMarkerUnconfirmed(RuntimeError):
    pass


class VisualMapNavigation:
    def __init__(self, calibration, reference, patches, capture, keys, click, foreground,
                 map_scan=0x32, zoom_levels=(), aerial_odyle=()):
        self.calibration = calibration
        self.reference = reference
        self.patches = patches
        self.capture = capture
        self.keys = keys
        self.click = click
        self.foreground = foreground
        self.map_scan = map_scan
        self.zoom_levels = zoom_levels
        self.aerial_odyle = frozenset(tuple(point) for point in aerial_odyle)
        self.alignment_frame = None
        self.alignment = None

    def is_aerial_odyle(self, world):
        return tuple(round(axis, 1) for axis in world[:2]) in self.aerial_odyle

    def verify_point(self, goal, frame):
        if self.zoom_levels:
            return self.calibration.verified_zoomed_click_point(goal, frame, self.reference,
                                                               self.patches, self.zoom_levels)
        return self.calibration.verified_click_point(goal, frame, self.reference, self.patches)

    def preview(self, goal):
        if self.calibration.click_point(goal, self.reference.size) is None:
            raise RuntimeError('O destino está fora da área calibrada do mapa.')
        frame, _ = self.capture()
        point = self.project_visible(goal, frame)
        if point is None:
            raise RuntimeError('O mapa aberto não alinhou com a referência salva. Ajuste o zoom e a centralização.')
        return point

    def feature_alignment(self, frame):
        if frame is not self.alignment_frame:
            self.alignment = self.calibration.feature_map_transform(frame, self.reference)
            self.alignment_frame = frame
        return self.alignment

    def destination_outside_view(self, goal, frame):
        alignment = self.feature_alignment(frame)
        return alignment is not None and self.calibration.transformed_click_point(goal, frame, alignment) is None

    def project_visible(self, goal, frame):
        return self.verify_point(goal, frame) or self.calibration.transformed_click_point(
            goal, frame, self.feature_alignment(frame),
        )

    def odyle_destination(self, resting=()):
        origin = self.calibration.world_origin
        candidates = [point for point in self.aerial_odyle
                      if point not in resting and self.calibration.click_point(point, self.reference.size) is not None]
        if not candidates:
            if self.aerial_odyle:
                raise RuntimeError('Nenhum ponto de Odyle disponivel na area calibrada.')
            raise RuntimeError('Importe a rota aérea de Odyle de Verteron primeiro.')
        return min(candidates, key=lambda point: (math.dist(origin, point), point))

    def preview_odyle(self, resting=()):
        target = self.odyle_destination(resting)
        return target, self.preview(target)

    @staticmethod
    def route_glow(frame, point):
        x, y = point
        crop = frame.crop((x - 14, y - 14, x + 15, y + 15)).convert('RGB')
        pixels = getattr(crop, 'get_flattened_data', crop.getdata)()
        return sum(b >= 175 and g >= 145 and b - r >= 28 and g - r >= 17
                   for r, g, b in pixels)

    @staticmethod
    def route_marker(frame, point):
        import cv2
        import numpy as np

        x, y = point
        radius = 24
        crop = frame.crop((x - radius, y - radius, x + radius + 1, y + radius + 1)).convert('RGB')
        r, g, b = np.asarray(crop, dtype=np.int16).transpose(2, 0, 1)
        blue = (b >= 165) & (g >= 140) & (b - r >= 20) & (g - r >= 13)
        _, labels, stats, centers = cv2.connectedComponentsWithStats(blue.astype(np.uint8))
        core = (r >= 170) & (g >= 217) & (b >= 235) & (b - r >= 14)
        for label, ((_, _, width, height, area), center) in enumerate(zip(stats[1:], centers[1:]), 1):
            if (7 <= width <= 17 and 7 <= height <= 17 and abs(width - height) <= 4
                    and 24 <= area <= .78 * width * height
                    and math.dist(center, (radius, radius)) <= 12
                    and np.count_nonzero(core & (labels == label)) >= 3):
                return True
        return False

    def mark_visible_odyle(self, click, *, target=None, open_map=None, cancelled=lambda: False,
                           route_dialog=None, check_priority=lambda: None):
        check_priority()
        if cancelled() or not self.foreground():
            raise RuntimeError('Deixe o mapa aberto com o AION 2 em primeiro plano.')
        target = self.odyle_destination() if target is None else target
        before, bounds = self.capture()
        point = self.project_visible(target, before)
        if point is None and open_map is not None and not cancelled() and self.foreground():
            open_map()
            time.sleep(.8)
            if not cancelled() and self.foreground():
                before, bounds = self.capture()
                point = self.project_visible(target, before)
        if point is None:
            raise RuntimeError('Abra o mapa de Verteron para iniciar o trajeto.')
        baseline = self.route_glow(before, point)
        if self.route_marker(before, point):
            raise RouteMarkerUnconfirmed('Já existe um marcador azul junto ao destino.')
        check_priority()
        if cancelled() or not self.foreground():
            raise RuntimeError('Marcacao cancelada antes do clique.')
        click(bounds[0] + point[0], bounds[1] + point[1])
        for attempt in range(20):
            time.sleep(.12)
            check_priority()
            if cancelled() or not self.foreground():
                break
            after, current_bounds = self.capture()
            if current_bounds != bounds:
                break
            if self.route_glow(after, point) >= max(55, baseline + 45) or self.route_marker(after, point):
                return point
            if route_dialog is not None and attempt % 3 == 0 and route_dialog(after):
                return point
        raise RouteMarkerUnconfirmed('Clique enviado, mas o marcador azul da rota não foi confirmado.')

    def mark(self, goal):
        if self.calibration.click_point(goal, self.reference.size) is None:
            raise RuntimeError('O destino está fora da área calibrada do mapa.')
        if not self.foreground():
            raise RuntimeError('Coloque o Aion 2 em primeiro plano para marcar o mapa.')
        frame, bounds = self.capture()
        point = self.verify_point(goal, frame)
        if point is None:
            self.keys(self.map_scan)
            for _ in range(8):
                time.sleep(0.2)
                if not self.foreground():
                    raise RuntimeError('O jogo perdeu o foco durante a marcação.')
                frame, bounds = self.capture()
                point = self.verify_point(goal, frame)
                if point is not None:
                    break
        if point is None:
            raise RuntimeError('O mapa atual não corresponde à calibração salva.')
        if not self.foreground() or not self.click(bounds[0] + point[0], bounds[1] + point[1]):
            raise RuntimeError('O clique no mapa não foi enviado à janela do jogo.')
        self.keys(0x01)  # Escape closes the verified map.
        return point

    @classmethod
    def load(cls, path, hwnd):
        from ctypes import byref, sizeof, windll
        from ctypes.wintypes import HWND, POINT, UINT
        from PIL import Image
        from .auto_relog import INPUT, KI
        from .quest_tracker import capture_quest_tracker

        path = Path(path)
        config = json.loads(path.read_text(encoding='utf-8'))
        map_scan = config.get('map_scan', 0x32)
        if type(map_scan) is not int or not 1 <= map_scan <= 0x7F:
            raise ValueError('Código de tecla inválido na calibração do mapa.')
        zoom_levels = config.get('zoom_levels', [])
        if (not isinstance(zoom_levels, list) or len(zoom_levels) > 4
                or any(type(zoom) not in (int, float) or not math.isfinite(zoom)
                       or not 0.65 <= zoom <= 1.5 for zoom in zoom_levels)):
            raise ValueError('Escalas inválidas na calibração do mapa.')
        aerial_odyle = config.get('aerial_odyle', [])
        if (not isinstance(aerial_odyle, list) or len(aerial_odyle) > 10000
                or any(not isinstance(point, list) or len(point) != 2
                       or any(type(axis) not in (int, float) or not -1e7 <= axis <= 1e7 for axis in point)
                       for point in aerial_odyle)):
            raise ValueError('Marcadores Odyle invalidos na calibracao.')
        with Image.open(path.with_suffix('.png')) as image:
            reference = image.convert('RGB')
        calibration = MapCalibration.fit(reference.size, config['landmarks'], config['click_bounds'])
        user32 = windll.user32
        user32.GetForegroundWindow.restype = HWND
        user32.WindowFromPoint.argtypes = [POINT]
        user32.WindowFromPoint.restype = HWND
        user32.GetAncestor.argtypes = [HWND, UINT]
        user32.GetAncestor.restype = HWND

        def foreground():
            return user32.GetForegroundWindow() == hwnd

        def keys(scan):
            if not foreground():
                raise RuntimeError('O jogo perdeu o foco durante a marcação.')
            down, up = INPUT(type=1), INPUT(type=1)
            down.ki = KI(0, scan, 0x0008, 0, 0)
            up.ki = KI(0, scan, 0x000A, 0, 0)
            if user32.SendInput(1, byref(down), sizeof(INPUT)) != 1:
                raise RuntimeError('O Windows recusou a tecla do mapa.')
            try:
                time.sleep(0.10)
            finally:
                if user32.SendInput(1, byref(up), sizeof(INPUT)) != 1:
                    raise RuntimeError('O Windows não confirmou a liberação da tecla do mapa.')

        def click(x, y):
            hit = user32.WindowFromPoint(POINT(x, y))
            if not foreground() or not hit or user32.GetAncestor(hit, 2) != hwnd:
                return False
            if not user32.SetCursorPos(x, y) or not foreground():
                return False
            user32.mouse_event(0x0008, 0, 0, 0, 0)
            user32.mouse_event(0x0010, 0, 0, 0, 0)
            return True

        return cls(calibration, reference, config['patches'],
                   lambda: capture_quest_tracker(hwnd, full_window=True), keys, click, foreground,
                   map_scan, zoom_levels, aerial_odyle)
