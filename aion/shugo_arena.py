"""Identify the participant and ranking panels that appear in the festival arena."""
import base64
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageStat


def text_mask(image):
    rgb = image.convert('RGB')
    pixels = getattr(rgb, 'get_flattened_data', rgb.getdata)()
    mask = Image.new('L', image.size)
    mask.putdata([255 if min(r, g, b) >= 165 and max(r, g, b) - min(r, g, b) <= 45 else 0
                  for r, g, b in pixels])
    return mask


def pane_lines(frame):
    if frame.width < 1100 or frame.height < 600:
        return []
    pane = text_mask(frame.crop((round(frame.width * .74), 0, frame.width, round(frame.height * .31))))
    pixels = pane.tobytes()
    width = pane.width
    column_totals = [sum(pixels[x + y * width] for y in range(3, 19)) for x in range(width)]
    lines = []
    for y in range(3, pane.height - 16):
        columns = [x for x, total in enumerate(column_totals) if total]
        outgoing, incoming = y * width, (y + 16) * width
        for x in range(width):
            column_totals[x] += pixels[incoming + x] - pixels[outgoing + x]
        regions = []
        for x in columns:
            if not regions or x - regions[-1][1] > 7:
                regions.append([x, x])
            else:
                regions[-1][1] = x
        for x0, x1 in regions:
            if not 32 <= x1 - x0 <= 235:
                continue
            line = pane.crop((x0, y, x1 + 1, y + 16))
            bounds = line.getbbox()
            if bounds and 8 <= bounds[3] - bounds[1] <= 16:
                line = line.crop(bounds)
                lines.append(line)
    return lines


def read_arena_panel(frame, references):
    seen = set()
    for line in pane_lines(frame):
        for name, expected_width, reference in references:
            if name == 'score' and line.width >= expected_width:
                candidate = line.crop((0, 0, expected_width, line.height))
            elif abs(line.width - expected_width) <= max(5, expected_width * .08):
                candidate = line
            else:
                continue
            if ImageStat.Stat(ImageChops.difference(reference, candidate.resize((96, 16)))).mean[0] <= 27:
                seen.add(name)
    if {'ranking', 'score'} <= seen:
        return 'active'
    if 'participants' in seen:
        return 'waiting'
    return None


def load_arena_references(path):
    rows = json.loads(Path(path).read_text(encoding='ascii'))
    if not isinstance(rows, list) or len(rows) != 3:
        raise ValueError('Referências da arena do Shugo inválidas.')
    return [(name, width, Image.frombytes('L', (96, 16), base64.b64decode(data, validate=True)))
            for name, width, data in rows]
