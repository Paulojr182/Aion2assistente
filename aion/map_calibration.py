"""Convert verified world-map landmarks to client coordinates."""
from dataclasses import dataclass
import math
from statistics import median


def align_catalog_points(screen_points, world_points, units_per_pixel, world_offset, *, tolerance=400):
    """Refine an approximate atlas alignment using mutually unique nearby markers."""
    if not math.isfinite(units_per_pixel) or units_per_pixel <= 0 or tolerance <= 0:
        raise ValueError('Escala ou tolerância inválida para alinhar os nós.')
    world_points = set(world_points)
    matches = {}
    offset = tuple(world_offset)
    for _ in range(3):
        candidates = []
        for node, screen in screen_points.items():
            projected = tuple(axis * units_per_pixel + shift for axis, shift in zip(screen, offset))
            if not world_points:
                break
            nearest = min(world_points, key=lambda world: math.dist(projected, world))
            difference = math.dist(projected, nearest)
            if difference <= tolerance:
                candidates.append((difference, node, nearest))
        matches = {}
        assigned = set()
        for _, node, world in sorted(candidates):
            if world not in assigned:
                matches[node] = world
                assigned.add(world)
        if len(matches) < 3 or len(matches) * 4 < len(screen_points) * 3:
            raise ValueError('O mapa e o catálogo não têm referências suficientes em comum.')
        offset = tuple(median(world[i] - units_per_pixel * screen_points[node][i]
                              for node, world in matches.items()) for i in (0, 1))
    return matches, offset


@dataclass(frozen=True)
class MapCalibration:
    size: tuple[int, int]
    world_origin: tuple[float, float]
    screen_origin: tuple[float, float]
    scale: tuple[float, float]
    click_bounds: tuple[int, int, int, int]

    @classmethod
    def fit(cls, size, landmarks, click_bounds):
        """Fit separate X/Y axes and require a third, independent landmark."""
        if len(landmarks) < 3:
            raise ValueError('Use pelo menos três referências no mapa.')
        left, top, right, bottom = click_bounds
        if not (0 <= left < right <= size[0] and 0 <= top < bottom <= size[1]):
            raise ValueError('Área clicável fora da janela.')
        if any(not all(math.isfinite(value) for value in (*world, *screen))
               or not (left <= screen[0] < right and top <= screen[1] < bottom)
               for world, screen in landmarks):
            raise ValueError('Referência do mapa inválida.')

        world_origin = tuple(sum(world[i] for world, _ in landmarks) / len(landmarks) for i in (0, 1))
        screen_origin = tuple(sum(screen[i] for _, screen in landmarks) / len(landmarks) for i in (0, 1))
        scale = []
        for i in (0, 1):
            world_offsets = [world[i] - world_origin[i] for world, _ in landmarks]
            screen_offsets = [screen[i] - screen_origin[i] for _, screen in landmarks]
            spread = sum(offset ** 2 for offset in world_offsets)
            if not spread or max(screen_offsets) - min(screen_offsets) < 50:
                raise ValueError('As referências precisam estar separadas nos dois eixos.')
            scale.append(sum(a * b for a, b in zip(world_offsets, screen_offsets)) / spread)
        if min(abs(v) for v in scale) < 1e-6 or abs(abs(scale[0] / scale[1]) - 1) > 0.05:
            raise ValueError('Escala inconsistente entre os eixos do mapa.')
        calibration = cls(tuple(size), world_origin, screen_origin, tuple(scale), tuple(click_bounds))
        if any(math.dist(calibration.project(world), screen) > 3 for world, screen in landmarks):
            raise ValueError('As referências não correspondem à mesma posição e zoom do mapa.')
        return calibration

    def project(self, world):
        return tuple(self.screen_origin[i] + (world[i] - self.world_origin[i]) * self.scale[i] for i in (0, 1))

    def click_point(self, world, size):
        if tuple(size) != self.size or not all(math.isfinite(value) for value in world[:2]):
            return None
        x, y = (round(value) for value in self.project(world))
        left, top, right, bottom = self.click_bounds
        return (x, y) if left <= x < right and top <= y < bottom else None

    def verified_click_point(self, world, frame, reference, patches):
        """Use terrain patches to verify scale and locate a modest map translation."""
        from PIL import ImageChops, ImageStat

        point = self.click_point(world, reference.size)
        if point is None or len(patches) < 3:
            return None
        width, height = reference.size
        if abs((frame.width / frame.height) / (width / height) - 1) > 0.04:
            return None
        current = frame.convert('L').resize(reference.size)
        left, top, right, bottom = self.click_bounds
        templates = []
        for x, y, x2, y2 in patches:
            if not (left <= x <= x2 - 16 < x2 <= right and top <= y <= y2 - 16 < y2 <= bottom):
                return None
            expected = reference.crop((x, y, x2, y2)).convert('L')
            if ImageStat.Stat(expected).stddev[0] < 12:
                return None
            templates.append(((x, y, x2, y2), expected.resize((16, 16))))

        def score(dx, dy):
            worst = 0.0
            for (x, y, x2, y2), expected in templates:
                if not (0 <= x + dx < x2 + dx <= width and 0 <= y + dy < y2 + dy <= height):
                    return float('inf')
                observed = current.crop((x + dx, y + dy, x2 + dx, y2 + dy)).resize((16, 16))
                worst = max(worst, ImageStat.Stat(ImageChops.difference(expected, observed)).mean[0])
            return worst

        dx = dy = 0
        if score(0, 0) > 8:
            original = reference.convert('L')
            for (x, y, x2, y2), expected in templates:
                for tx, ty in ((16, 0), (0, 16)):
                    if x2 + tx > width or y2 + ty > height:
                        return None
                    shifted = original.crop((x + tx, y + ty, x2 + tx, y2 + ty)).resize((16, 16))
                    if ImageStat.Stat(ImageChops.difference(expected, shifted)).mean[0] < 5:
                        return None
            offsets = range(-96, 97, 8)
            candidates = sorted((score(x, y), x, y) for x in offsets for y in offsets)
            _, cx, cy = candidates[0]
            best, dx, dy = min((score(x, y), x, y)
                               for x in range(cx - 7, cx + 8) for y in range(cy - 7, cy + 8))
            if best > 8 or any(value <= best + 3 and math.hypot(x - dx, y - dy) >= 16
                               for value, x, y in candidates):
                return None
        x, y = point[0] + dx, point[1] + dy
        if not (left <= x < right and top <= y < bottom):
            return None
        return (round(x * frame.width / width), round(y * frame.height / height))

    def feature_map_transform(self, frame, reference):
        """Align terrain after the map has been zoomed or centered elsewhere."""
        try:
            import cv2
            import numpy as np
        except ImportError:
            return None
        detector = cv2.SIFT_create(nfeatures=6500, contrastThreshold=.025)
        left, top, right, bottom = self.click_bounds
        ref_scale, screen_scale = .75, .50
        ref = cv2.resize(np.asarray(reference.convert('L')), None, fx=ref_scale, fy=ref_scale)
        screen = cv2.resize(np.asarray(frame.convert('L')), None, fx=screen_scale, fy=screen_scale)
        mask = np.zeros(ref.shape, dtype=np.uint8)
        x0, y0, x1, y1 = (round(value * ref_scale) for value in (left, top, right, bottom))
        mask[y0:y1, x0:x1] = 255
        screen_mask = np.zeros(screen.shape, dtype=np.uint8)
        h, w = screen.shape
        screen_mask[round(.11 * h):round(.96 * h), round(.18 * w):round(.97 * w)] = 255
        ref_keys, ref_features = detector.detectAndCompute(ref, mask)
        screen_keys, screen_features = detector.detectAndCompute(screen, screen_mask)
        if ref_features is None or screen_features is None or len(screen_keys) < 2:
            return None
        pairs = cv2.BFMatcher().knnMatch(ref_features, screen_features, k=2)
        unique = {}
        for first, second in sorted(pairs, key=lambda pair: pair[0].distance):
            if first.distance < .72 * second.distance:
                unique.setdefault(first.trainIdx, first)
        good = tuple(unique.values())
        if len(good) < 12:
            return None
        source = np.float32([ref_keys[item.queryIdx].pt for item in good]) / ref_scale
        target = np.float32([screen_keys[item.trainIdx].pt for item in good]) / screen_scale
        transform, inliers = cv2.estimateAffinePartial2D(
            source, target, method=cv2.RANSAC, ransacReprojThreshold=4.0,
        )
        if transform is None or inliers is None:
            return None
        matched = source[inliers.ravel() == 1]
        if len(matched) < max(12, len(good) * .3) or min(np.ptp(matched, axis=0)) < 120:
            return None
        scale = transform[0, 0]
        if not .25 <= scale <= 4 or abs(transform[1, 0]) > scale * .02:
            return None
        return transform

    def transformed_click_point(self, world, frame, transform):
        point = self.click_point(world, self.size)
        if point is None or transform is None:
            return None
        x, y = (round(value) for value in transform @ (*point, 1))
        left, top, right, bottom = self.click_bounds
        if (max(.18, left / self.size[0]) * frame.width <= x < right * frame.width / self.size[0]
                and top * frame.height / self.size[1] <= y < bottom * frame.height / self.size[1]):
            return x, y
        return None

    def preview_feature_point(self, world, frame, reference):
        return self.transformed_click_point(world, frame, self.feature_map_transform(frame, reference))

    def verified_zoomed_click_point(self, world, frame, reference, patches, zoom_levels):
        """Match an explicitly calibrated zoom and map the result back to the client."""
        from PIL import Image

        point = self.verified_click_point(world, frame, reference, patches)
        if point is not None:
            return point
        matches = []
        center_x, center_y = frame.width / 2, frame.height / 2
        for zoom in zoom_levels:
            offset_x, offset_y = center_x * (1 - zoom), center_y * (1 - zoom)
            normalized = frame.transform(frame.size, Image.Transform.AFFINE,
                                         (zoom, 0, offset_x, 0, zoom, offset_y),
                                         resample=Image.Resampling.BILINEAR)
            point = self.verified_click_point(world, normalized, reference, patches)
            if point is None:
                continue
            x = round(point[0] * zoom + offset_x)
            y = round(point[1] * zoom + offset_y)
            left, top, right, bottom = self.click_bounds
            if (left <= x * self.size[0] / frame.width < right
                    and top <= y * self.size[1] / frame.height < bottom):
                matches.append((x, y))
        if matches and all(math.dist(matches[0], point) <= 3 for point in matches):
            return matches[0]
        return None
