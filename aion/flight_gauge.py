"""Read a calibrated flight gauge from the unobscured game HUD."""
import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageStat


class FlightGauge:
    def __init__(self, full, empty, slots, anchor):
        self.size = full.size
        if empty.size != self.size or len(slots) < 20 or len(set(map(tuple, slots))) != len(slots):
            raise ValueError('A barra precisa de referências cheia e vazia com pelo menos 20 amostras.')
        for left, top, right, bottom in [anchor, *slots]:
            if not (0 <= left < right <= full.width and 0 <= top < bottom <= full.height):
                raise ValueError('Amostra da barra fora da janela do jogo.')
        self.anchor = tuple(anchor)
        self.anchor_image = full.crop(self.anchor).convert('L')
        if (ImageStat.Stat(self.anchor_image).stddev[0] < 15
                or ImageStat.Stat(ImageChops.difference(self.anchor_image,
                     empty.crop(self.anchor).convert('L'))).mean[0] > 8):
            raise ValueError('A referência fixa do HUD não coincide nas duas imagens.')
        self.samples = []
        for box in slots:
            filled, drained = (self.color(image, box) for image in (full, empty))
            contrast = math.dist(filled, drained)
            if contrast < 50:
                raise ValueError('Uma amostra não distingue a barra cheia da vazia.')
            self.samples.append((tuple(box), filled, drained, contrast))

    @staticmethod
    def color(frame, box):
        return ImageStat.Stat(frame.crop(box).convert('RGB')).median

    @classmethod
    def load(cls, path):
        path = Path(path)
        config = json.loads(path.read_text(encoding='utf-8'))
        with Image.open(path.with_name('flight_gauge_full.png')) as full, \
                Image.open(path.with_name('flight_gauge_empty.png')) as empty:
            return cls(full, empty, config['slots'], config['anchor'])

    def ratio(self, frame):
        if frame.size != self.size:
            return None
        delta = ImageChops.difference(self.anchor_image, frame.crop(self.anchor).convert('L'))
        if ImageStat.Stat(delta).mean[0] > 8:
            return None
        count = 0
        seen_empty = False
        for box, full, empty, contrast in self.samples:
            color = self.color(frame, box)
            to_full, to_empty = math.dist(color, full), math.dist(color, empty)
            if to_full <= contrast * 0.25 and not seen_empty:
                count += 1
            elif to_empty <= contrast * 0.25:
                seen_empty = True
            else:
                return None
        return count / len(self.samples)


class WingRing:
    """Estimate the visible fraction of the flight ring in the 1080p HUD."""
    box = (605, 1017, 669, 1080)
    center = (32, 31)
    icon_box = (22, 17, 42, 47)

    def __init__(self, reference, airborne=None):
        self.reference = reference.convert('RGB')
        if self.reference.size != (64, 63):
            raise ValueError('Referencia do anel de voo incompatível.')
        self.icon = self.reference.crop(self.icon_box).convert('L')
        self.air_icon = airborne.crop(self.icon_box).convert('L') if airborne is not None else None
        self.air_arc = (
            (510, 839), (520, 832), (530, 827), (540, 822), (550, 819),
            (560, 816), (570, 814), (580, 814), (590, 813), (600, 813),
            (610, 815), (620, 817), (630, 821), (640, 824), (650, 829), (660, 835),
        )
        self.air_offset = (0, 0)
        self.samples = []
        for degrees in range(0, 360, 4):
            angle = math.radians(degrees)
            points = [(round(self.center[0] + radius * math.cos(angle)),
                       round(self.center[1] + radius * math.sin(angle))) for radius in (22, 23)]
            if self.lit(self.reference, points):
                self.samples.append(points)
        if len(self.samples) < 50:
            raise ValueError('O anel de voo cheio nao foi identificado na referencia.')

    @staticmethod
    def lit(image, points):
        return any(g >= 110 and g - r >= 40 and b - r >= 30
                   for r, g, b in (image.getpixel(point) for point in points))

    @staticmethod
    def arc_fraction(filled):
        count = sum(filled)
        if count < 5:
            return None
        first = filled.index(True)
        last = len(filled) - filled[::-1].index(True)
        if last < len(filled) - 1 or sum(filled[first:last]) < .8 * (last - first):
            return None
        return count / len(filled)

    def airborne_ratio(self, frame):
        if self.air_icon is None or frame.size != (1920, 1080):
            return None
        icon = frame.crop(self.box).crop(self.icon_box).convert('L')
        if ImageStat.Stat(ImageChops.difference(self.icon, icon)).mean[0] <= 13:
            return None
        frame = frame.convert('RGB')

        def read(offset):
            dx, dy = offset
            return self.arc_fraction([
                self.lit(frame, [(x + dx + edge, y + dy) for edge in range(-2, 3)])
                for y, x in self.air_arc
            ])

        cached = read(self.air_offset)
        if cached is not None:
            return cached
        try:
            import numpy as np
        except ImportError:
            return None
        left, top = 720, 350
        rgb = np.asarray(frame.crop((left, top, 940, 830)), dtype=np.int16)
        r, g, b = rgb.transpose(2, 0, 1)
        mask = (g >= 110) & (g - r >= 40) & (b - r >= 30)
        xs = np.arange(-65, 66)
        ys = np.arange(-140, 141)
        score = np.zeros((len(ys), len(xs)), dtype=np.uint8)
        for y, x in self.air_arc:
            columns = [x - left + xs + edge for edge in range(-2, 3)]
            rows = (y - top + ys)[:, None]
            score += np.logical_or.reduce([mask[rows, column] for column in columns])
        for _ in range(24):
            yi, xi = np.unravel_index(score.argmax(), score.shape)
            if score[yi, xi] < 7:
                return None
            offset = (int(xs[xi]), int(ys[yi]))
            ratio = read(offset)
            if ratio is not None:
                self.air_offset = offset
                return ratio
            score[max(0, yi - 3):yi + 4, max(0, xi - 2):xi + 3] = 0
        return None

    def ratio(self, frame):
        if frame.size != (1920, 1080):
            return None
        hud = frame.crop(self.box).convert('RGB')
        icon_delta = ImageChops.difference(self.icon, hud.crop(self.icon_box).convert('L'))
        if ImageStat.Stat(icon_delta).mean[0] > 13:
            return None
        return sum(self.lit(hud, points) for points in self.samples) / len(self.samples)
