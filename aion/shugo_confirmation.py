"""Recognize known festival confirmation text in a verified generic popup."""
import base64
import json
from pathlib import Path
import zlib

from PIL import Image, ImageChops, ImageStat


def load_confirmation_references(path):
    rows = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(rows, list) or len(rows) != 3:
        raise ValueError('Referências de confirmação do Shugo inválidas.')
    references = []
    for row in rows:
        stage, width = row['stage'], row['width']
        if stage not in ('confirm_entry', 'confirm_rewards', 'confirm_exit') or not 1 < width < 3.1:
            raise ValueError('Referência de confirmação desconhecida.')
        try:
            raw = zlib.decompressobj().decompress(base64.b64decode(row['mask'], validate=True), 3073)
        except zlib.error as exc:
            raise ValueError('Imagem de referência inválida.') from exc
        if len(raw) != 3072:
            raise ValueError('Imagem de referência inválida.')
        references.append((stage, width, Image.frombytes('L', (192, 16), raw)))
    return references


def popup_line_signatures(frame):
    """Extract centered white title lines above a pair of confirmation buttons."""
    rgb = frame.convert('RGB')
    pixels = rgb.load()
    candidates = set()
    for y in range(round(frame.height * .25), round(frame.height * .92), 4):
        start = None
        for x in range(round(frame.width * .34), round(frame.width * .82)):
            r, g, b = pixels[x, y]
            if r >= 157 and 83 <= g < r and b < g * .62:
                if start is None:
                    start = x
            elif start is not None:
                width = x - start
                if 145 <= width <= 265:
                    candidates.add((start // 4 * 4, y, width // 4 * 4))
                start = None
    signatures = []
    for start, y, width in sorted(candidates):
        center = start - 3
        left = max(0, round(center - 1.6 * width))
        right = min(frame.width, round(center + 1.6 * width))
        top = max(0, round(y - .86 * width))
        bottom = max(0, round(y - .38 * width))
        if bottom <= top:
            continue
        band = rgb.crop((left, top, right, bottom))
        mask = Image.new('L', band.size)
        colors = getattr(band, 'get_flattened_data', band.getdata)()
        mask.putdata([255 if min(r, g, b) >= 183 and max(r, g, b) - min(r, g, b) <= 36 else 0
                      for r, g, b in colors])
        rows = mask.load()
        span_start = None
        for row in range(mask.height + 1):
            ink = row < mask.height and sum(rows[x, row] != 0 for x in range(mask.width)) >= 8
            if ink and span_start is None:
                span_start = row
            if not ink and span_start is not None:
                if 8 <= row - span_start <= 24:
                    line = mask.crop((0, span_start, mask.width, row))
                    a, b, c, d = line.getbbox()
                    if abs((a + c) / 2 + left - center) <= 12 and 1.0 < (c - a) / width < 3.1:
                        signature = line.crop((a, b, c, d)).resize((192, 16))
                        signatures.append(((c - a) / width, signature))
                span_start = None
    return signatures


def classify_confirmation(frame, references):
    matches = set()
    for width, image in popup_line_signatures(frame):
        for stage, expected_width, template in references:
            if abs(width - expected_width) > .13:
                continue
            difference = ImageStat.Stat(ImageChops.difference(image, template)).mean[0]
            if difference < 32:
                matches.add(stage)
    return next(iter(matches)) if len(matches) == 1 else None
