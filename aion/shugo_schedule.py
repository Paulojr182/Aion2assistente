"""Find the merchants' card on the confirmed festival schedule."""
import base64
import json
from pathlib import Path
import time

from PIL import Image, ImageChops, ImageOps, ImageStat


def load_merchant_templates(path):
    encoded = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(encoded, list) or not 1 <= len(encoded) <= 4:
        raise ValueError('Referência do cartão de Shugo inválida.')
    return [Image.frombytes('L', (32, 32), base64.b64decode(item, validate=True)) for item in encoded]


def enter_merchants_event(observe, click, press, *, sleep=time.sleep):
    state = observe()
    card = state.get('merchants_card')
    if state.get('stage') != 'schedule' or not card or not card['entry_available']:
        raise RuntimeError('Os Comerciantes Shugo não estão confirmados com entrada disponível.')
    if not card['selected']:
        if not click(*card['center']):
            raise RuntimeError('Não foi possível selecionar o cartão dos Comerciantes Shugo.')
        for _ in range(4):
            sleep(.15)
            state = observe()
            card = state.get('merchants_card')
            if state.get('stage') != 'schedule' or not card or not card['entry_available']:
                raise RuntimeError('A entrada dos Comerciantes Shugo deixou de estar disponível.')
            if card['selected']:
                break
        else:
            raise RuntimeError('O jogo não confirmou a seleção dos Comerciantes Shugo.')
    press()
    for _ in range(6):
        sleep(.15)
        state = observe()
        if state.get('confirmation') == 'confirm_entry':
            press()
            return True
        if state.get('stage') not in ('schedule', 'unverified_confirmation'):
            break
    raise RuntimeError('O jogo não mostrou a confirmação de teleporte dos Comerciantes Shugo.')


def find_merchants_card(frame, templates):
    if frame.width < 1100 or frame.height < 650:
        return None
    grey = frame.convert('L')
    templates = tuple(ImageOps.autocontrast(template) for template in templates)
    if not templates:
        return None
    width, height = 230, 250

    def measure(x, y):
        candidate = ImageOps.autocontrast(grey.crop((x, y, x + width, y + height)).resize((32, 32)))
        return min(ImageStat.Stat(ImageChops.difference(template, candidate)).mean[0] for template in templates)

    candidates = sorted((measure(x, y), x, y)
                        for x in range(round(frame.width * .18), round(frame.width * .81), 12)
                        for y in range(round(frame.height * .075), round(frame.height * .20), 12))
    _, cx, cy = candidates[0]
    score, x, y = min((measure(x, y), x, y)
                      for x in range(cx - 10, cx + 11, 2)
                      for y in range(cy - 10, cy + 11, 2))
    if score > 23 or any(value < score + 4 and abs(other_x - x) > width / 2
                         for value, other_x, _ in candidates):
        return None
    left, top = x - 25, y - 15
    border = frame.crop((left - 8, top + 4, left + 5, top + 150)).convert('RGB')
    entry = frame.crop((left + 25, top + 383, left + 245, top + 423)).convert('RGB')
    if border.width <= 0 or entry.width <= 0:
        return None

    def fraction(image, predicate):
        data = getattr(image, 'get_flattened_data', image.getdata)()
        return sum(predicate(r, g, b) for r, g, b in data) / (image.width * image.height)

    cyan = fraction(border, lambda r, g, b: b >= 145 and b - r >= 20 and g >= 120)
    green = fraction(entry, lambda r, g, b: g >= 42 and g - r >= 18 and g >= b + 5)
    return {'center': (left + 138, top + 210), 'selected': cyan >= .06, 'entry_available': green >= .2}
