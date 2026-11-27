"""Verify the title of the Merchants Shugo results screen before claiming rewards."""
import base64
from pathlib import Path
import time

from PIL import Image, ImageChops, ImageStat


def result_title_signatures(frame):
    rgb = frame.convert('RGB')
    x0, x1 = round(frame.width * .23), round(frame.width * .84)
    y0, y1 = round(frame.height * .04), round(frame.height * .27)
    area = rgb.crop((x0, y0, x1, y1))
    mask = Image.new('L', area.size)
    colors = getattr(area, 'get_flattened_data', area.getdata)()
    mask.putdata([255 if r >= 185 and g >= 175 and b >= 145 and r - b <= 68 else 0
                  for r, g, b in colors])
    pixels = mask.load()
    lines = []
    start = None
    for y in range(mask.height + 1):
        active = y < mask.height and sum(pixels[x, y] != 0 for x in range(mask.width)) >= 30
        if active and start is None:
            start = y
        if not active and start is not None:
            if 10 <= y - start <= 32:
                line = mask.crop((0, start, mask.width, y))
                left, top, right, bottom = line.getbbox()
                if 285 <= right - left <= 580:
                    lines.append(line.crop((left, top, right, bottom)).resize((192, 16)))
            start = None
    return lines


def read_merchants_result(frame, template):
    return any(ImageStat.Stat(ImageChops.difference(image, template)).mean[0] < 26
               for image in result_title_signatures(frame))


def load_result_template(path):
    raw = base64.b64decode(Path(path).read_text(encoding='ascii').strip(), validate=True)
    if len(raw) != 3072:
        raise ValueError('Referência do resultado do Shugo inválida.')
    return Image.frombytes('L', (192, 16), raw)


def open_merchants_rewards(observe, press, *, sleep=time.sleep):
    state = observe()
    if state.get('stage') != 'event_result' or state.get('merchants_result') is not True:
        raise RuntimeError('O resultado dos Comerciantes Shugo não está confirmado.')
    press()
    for _ in range(8):
        sleep(.15)
        state = observe()
        if state.get('stage') == 'reward_cards' and state.get('cards'):
            return True
        if state.get('stage') not in ('event_result', 'reward_cards'):
            break
    raise RuntimeError('As cinco cartas de recompensa não apareceram.')
