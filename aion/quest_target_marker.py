"""Read the quest diamond above the selected enemy's nameplate."""
import re

_HEALTH_BAR = re.compile(b'\x01{8,}')
_SELECTED_BAR_WIDTH = 108
_BRACKET = (
    '.+##.........', '.+####.......', '.++####......', '.+++####.....',
    '.++++####....', '..+++#####...', '#..+++#####..', '##..+++#####.',
    '#.+++++#####.', '#+++++#####..', '.++++#####...', '.+++####.....',
    '..+.###......', '..+###.......', '.+###........',
)
_WHITE = [(x, y) for y, row in enumerate(_BRACKET) for x, char in enumerate(row) if char == '#']
_CYAN = [(x, y) for y, row in enumerate(_BRACKET) for x, char in enumerate(row) if char == '+']


def selected_quest_marker(image, health_fraction=1.0):
    """True for a diamond on the selected nameplate, False if absent, None if unclear."""
    from PIL import ImageChops

    image = image.convert('RGB')
    width, height = image.size
    pixels = image.load()
    red, green, blue = image.split()
    red = ImageChops.darker(
        ImageChops.darker(red.point([int(v >= 225) for v in range(256)]),
                          green.point([int(35 <= v <= 70) for v in range(256)])),
        blue.point([int(55 <= v <= 95) for v in range(256)])).tobytes()
    candidates = set()
    expected_fill = _SELECTED_BAR_WIDTH * health_fraction
    fill_tolerance = max(10, expected_fill * 0.15)
    for match in _HEALTH_BAR.finditer(red):
        y, left = divmod(match.start(), width)
        length = match.end() - match.start()
        if y < 60 or left + length > width or abs(length - expected_fill) > fill_tolerance:
            continue
        if red[match.start() - width + length // 2]:
            continue
        if red[match.start() + width + length // 2:match.start() + width + length // 2 + 1] != b'\x01':
            continue
        bar_width = length if health_fraction >= 0.97 else _SELECTED_BAR_WIDTH
        center = left + bar_width // 2
        for bx in range(max(left + length, center + 48), min(width - 13, center + 220)):
            for by in range(y - 30, y - 17):
                if min(pixels[bx + 9, by + 7]) < 195:
                    continue
                white = sum(min(pixels[bx + dx, by + dy]) >= 195 for dx, dy in _WHITE)
                if white < len(_WHITE) * 0.78:
                    continue
                cyan = sum(g > 130 and b > 150 and b - r > 20
                           for dx, dy in _CYAN for r, g, b in [pixels[bx + dx, by + dy]])
                if cyan >= len(_CYAN) * 0.50:
                    candidates.add((center, y))
    if len(candidates) != 1:
        return None
    center, y = candidates.pop()
    return _diamond_above(pixels, width, center, y)


def _diamond_above(pixels, width, center, bar_y):
    def purple(x, y):
        r, g, b = pixels[x, y]
        return b > 98 and r > 64 and min(r, b) > g + 24

    if center < 14 or center + 14 >= width:
        return False
    for x in range(center - 4, center + 5):
        for y in range(bar_y - 59, bar_y - 38):
            core = sum(purple(x + dx, y + dy) for dx in range(-3, 4) for dy in range(-3, 4))
            if core < 36:
                continue
            tips = sum(purple(x + dx, y + dy) for dx, dy in ((0, -6), (0, 6), (-4, 0), (4, 0)))
            corners = sum(purple(x + dx, y + dy) for dx in (-6, 6) for dy in (-6, 6))
            if tips >= 3 and corners <= 1:
                return True
    return False
