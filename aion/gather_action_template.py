"""Fast visual tracking of a collection prompt learned from a verified HUD frame."""


class GatherActionTemplate:
    def __init__(self):
        self.template = None
        self.geometry = None

    @staticmethod
    def mask(image, box):
        import numpy as np

        gray = np.asarray(image.crop(box).convert('L'))
        return (gray >= 185).astype(np.uint8) * 255

    def learn(self, image, x, y):
        half_width = max(35, round(.035 * image.width))
        half_height = max(9, round(.013 * image.height))
        if not (half_width <= x < image.width - half_width and half_height <= y < image.height - half_height):
            return
        x0, y0, x1, y1 = x - half_width, y - half_height, x + half_width, y + half_height
        patch = self.mask(image, (x0, y0, x1, y1))
        density = patch.mean() / 255
        if .025 <= density <= .42:
            self.template = patch
            self.geometry = image.size, x0, y0, x1, y1

    def visible(self, image):
        if self.template is None or self.geometry[0] != image.size:
            return False
        import cv2

        _, x0, y0, x1, y1 = self.geometry
        dx, dy = max(24, image.width // 22), max(16, image.height // 18)
        search = self.mask(image, (max(0, x0 - dx), max(0, y0 - dy),
                                   min(image.width, x1 + dx), min(image.height, y1 + dy)))
        scores = cv2.matchTemplate(search, self.template, cv2.TM_CCOEFF_NORMED)
        return cv2.minMaxLoc(scores)[1] >= .92
