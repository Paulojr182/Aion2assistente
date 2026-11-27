"""Windows OCR for visual gathering evidence."""
import asyncio
import re
import unicodedata

from .gather_action_template import GatherActionTemplate


def normalized(text):
    accents = unicodedata.normalize('NFKD', text.casefold())
    return ''.join(char for char in accents if not unicodedata.combining(char))


class GatherHud:
    def __init__(self, od_label=None):
        try:
            from winrt.windows.globalization import Language
            from winrt.windows.media.ocr import OcrEngine
        except ImportError as exc:
            raise RuntimeError('O leitor OCR da coleta visual nao esta instalado.') from exc
        self.engine = OcrEngine.try_create_from_language(Language('pt-BR'))
        if self.engine is None:
            raise RuntimeError('O reconhecimento de texto em portugues nao esta disponivel no Windows.')
        self.action_template = GatherActionTemplate()
        self.action_frame = None
        self.action_result = False
        self.od_label = None
        if od_label is not None:
            import cv2
            from PIL import Image

            with Image.open(od_label) as reference:
                mask = self._label_mask(reference)
            points = cv2.findNonZero(mask)
            if points is None or len(points) < 12:
                raise ValueError('Referencia visual do rotulo Od invalida.')
            x, y, width, height = cv2.boundingRect(points)
            self.od_label = mask[y - 1:y + height + 1, x - 1:x + width + 1]

    @staticmethod
    def _label_mask(image):
        import numpy as np

        r, g, b = np.asarray(image.convert('RGB'), dtype=np.int16).transpose(2, 0, 1)
        return ((g >= 108) & (g - r >= 42) & (g - b >= 12)).astype(np.uint8) * 255

    def od_position(self, image):
        if self.od_label is None:
            return None
        import cv2

        mask = self._label_mask(image)
        boundary = round(image.height * .77)
        mask = mask[:boundary]
        best = None
        for scale in (1.0, .85, 1.15, .75, 1.30):
            template = cv2.resize(self.od_label, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
            height, width = template.shape
            if mask.shape[0] < height or mask.shape[1] < width:
                continue
            scores = cv2.matchTemplate(mask, template, cv2.TM_CCOEFF_NORMED)
            for _ in range(6):
                _, score, _, (x, y) = cv2.minMaxLoc(scores)
                if score < .72:
                    break
                # The cyan label has its own light gathering icon directly above it.
                center = x + width // 2
                if y >= 34:
                    icon = image.crop((center - 17, y - 44, center + 18, y - 6)).convert('RGB')
                    colors = getattr(icon, 'get_flattened_data', icon.getdata)()
                    white = sum(min(r, g, b) >= 178 and max(r, g, b) - min(r, g, b) < 42
                                for r, g, b in colors)
                    if 18 <= white <= 310 and (best is None or score > best[0]):
                        best = score, (center, y + height // 2)
                        if score >= .93:
                            return best[1]
                scores[max(0, y - height):y + height + 1, max(0, x - width):x + width + 1] = -1
        return best[1] if best is not None else None


    def lines(self, image, box, scale=2, *, positions=False):
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        bounds = tuple(round(edge * image.size[index % 2]) for index, edge in enumerate(box))
        crop = image.crop(bounds)
        crop = crop.resize((crop.width * scale, crop.height * scale)).convert('RGBA')
        writer = DataWriter()
        writer.write_bytes(crop.tobytes('raw', 'BGRA'))
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.BGRA8, crop.width, crop.height,
        )

        async def recognize():
            result = await self.engine.recognize_async(bitmap)
            if not positions:
                return [normalized(line.text) for line in result.lines]
            lines = []
            for line in result.lines:
                rectangles = [word.bounding_rect for word in line.words]
                if rectangles:
                    x = (min(rect.x for rect in rectangles) + max(rect.x + rect.width for rect in rectangles)) / 2
                    y = (min(rect.y for rect in rectangles) + max(rect.y + rect.height for rect in rectangles)) / 2
                    lines.append((normalized(line.text), (round(bounds[0] + x / scale),
                                                          round(bounds[1] + y / scale))))
            return lines

        try:
            return asyncio.run(recognize())
        finally:
            bitmap.close()

    def player_health(self, image):
        lines = self.lines(image, (.395, .879, .479, .911), scale=3)
        match = re.search(r'(\d[\d.]*)\s*/\s*(\d[\d.]*)', ' '.join(lines))
        if match is None:
            return None
        health, maximum = (int(value.replace('.', '')) for value in match.groups())
        if maximum < 1000 or not 0 <= health <= maximum or image.size != (1920, 1080):
            return None
        bar = image.crop((709, 960, 913, 969)).convert('RGB')
        pixels = bar.load()

        def red(x):
            for y in range(bar.height):
                r, g, b = pixels[x, y]
                if r >= 116 and r - g >= 49 and r - b >= 41:
                    return True
            return False

        filled = sum(red(x) for x in range(bar.width)) / bar.width
        if abs(filled - health / maximum) > .16:
            return None
        return health, maximum

    def incoming_attackers(self, image):
        found = set()
        for line in self.lines(image, (.005, .32, .46, .92), scale=2):
            match = re.search(
                r'([a-z][a-z0-9 \-]{3,65}?)\s+(?:causou|infligiu)\s+[\d.]+\s+(?:de\s+)?dano\s+(?:em|a)\s+voce\b',
                line,
            )
            if match is None:
                match = re.search(r'\bvoce\s+(?:sofreu|recebeu)\s+[\d.]+\s+(?:de\s+)?dano\s+'
                                  r'(?:de|do|da)\s+([a-z][a-z0-9 \-]{3,65})\s*[.!]?$', line)
            if match:
                found.add((match[1].strip(), line))
        return found

    def selected_aggressive(self, image, name):
        header = self.lines(image, (.32, 0, .70, .10), scale=3)
        label = re.escape(normalized(name))
        if any(re.fullmatch(rf'(?:nv\.?\s*\d+\s*)?{label}(?:\s+(?:nivel|nv\.?)\s*\d+)?'
                            r'(?:\s+agressivo)?', line.strip(' .|')) for line in header):
            return True
        return self.selected_hostile(image) == normalized(name)

    def selected_hostile(self, image):
        import cv2
        import numpy as np

        width, height = image.size
        rgb = np.asarray(image.convert('RGB'), dtype=np.int16)
        r, g, b = rgb.transpose(2, 0, 1)
        red = (r >= 135) & (r - g >= 75) & (r - b >= 65)
        yellow = (r >= 170) & (g >= 110) & (r - g >= 8) & (r - g < 115) & (g - b >= 65)
        found = []
        for line, (x, y) in self.lines(image, (.05, .06, .95, .73), positions=True):
            if not re.fullmatch(r'[a-z][a-z0-9 \-]{3,65}', line):
                continue
            if (yellow[max(0, y - 9):y + 10, max(0, x - 45):x + 46].sum() < 25
                    or red[y + 10:y + 24, max(0, x - 44):x + 45].sum() < 60
                    or red[y + 20:y + 36, max(0, x - 11):x + 12].sum() < 24):
                continue
            left, right = max(0, x - 57), min(width, x + 58)
            top, bottom = y + 42, min(height, y + 245)
            if bottom - top < 44 or right - left < 44:
                continue
            crop = rgb[top:bottom, left:right]
            low, high = crop.min(axis=2), crop.max(axis=2)
            white = ((low >= 145) & (high - low < 44)).astype(np.uint8) * 255
            circles = cv2.HoughCircles(cv2.GaussianBlur(white, (3, 3), 0), cv2.HOUGH_GRADIENT,
                                       1, 35, param1=75, param2=14, minRadius=20, maxRadius=38)
            if circles is not None and any(abs(left + center_x - x) <= 23 for center_x, _, _ in circles[0]):
                found.append(line)
        return found[0] if len(found) == 1 else None

    def damage_numbers_visible(self, image):
        import cv2
        import numpy as np

        width, height = image.size
        crop = image.crop((0, height // 5, width, height * 9 // 10)).convert('RGB')
        r, g, b = np.asarray(crop, dtype=np.int16).transpose(2, 0, 1)
        red = (r >= 135) & (r - g >= 75) & (r - b >= 65)
        _, _, stats, _ = cv2.connectedComponentsWithStats(red.astype(np.uint8))
        glyphs = [(x, y, w, h) for x, y, w, h, area in stats[1:]
                  if 7 <= w <= 18 and 13 <= h <= 22 and area >= .32 * w * h]
        return any(0 <= right_x - (x + w) <= 8 and abs(right_y - y) <= 3 and abs(right_h - h) <= 4
                   for x, y, w, h in glyphs for right_x, right_y, _, right_h in glyphs)

    def defeat_messages(self, image, name):
        return {line for line in self.lines(image, (.005, .32, .55, .92))
                if name in line and re.search(r'\bvoce\s+(?:derrotou|eliminou|abateu)\b', line)}

    def moving(self, image):
        return any('movimento' in line and re.search(r'autom.{0,2}tic', line)
                   for line in self.lines(image, (.32, .67, .72, .83), scale=3))

    def route_flight_dialog(self, image):
        lines = self.lines(image, (.28, .35, .91, .84))
        text = ' '.join(re.findall(r'\w+', ' '.join(lines)))
        return all(phrase in text for phrase in (
            'nao e possivel se mover pelo solo',
            'deseja alternar para o modo de voo e continuar',
            'confirmar',
        ))

    def map_panel_visible(self, image):
        lines = self.lines(image, (0, 0, .43, .38), scale=2)
        return any(re.search(r'\b(?:favorites list|lista de favoritos)\b|^\s*(?:mapa|map)\s*:\s*\w',
                             normalized(line)) for line in lines)

    def map_blocker(self, image):
        lines = self.lines(image, (.52, .02, .99, .30), scale=2)
        if any(re.search(r'\b(?:pareamento concluido|partida encontrada)\b', normalized(line))
               for line in lines):
            return 'O pareamento do AION 2 está aberto. Resolva o aviso e abra o mapa de Verteron antes de iniciar.'
        return None

    def flight_height(self, image, *, offset=(0, 0)):
        from PIL import ImageOps

        if image.size != (1920, 1080):
            return None
        dx, dy = offset
        text = image.crop((869 + dx, 653 + dy, 920 + dx, 675 + dy)).convert('L')
        readings = []
        for level in (160, 190):
            contrast = ImageOps.invert(text.point(lambda value: 255 if value > level else 0))
            lines = self.lines(contrast, (0, 0, 1, 1), scale=4)
            found = re.fullmatch(r'(\d{1,3}[.,]\d)\s*m', ' '.join(lines))
            if not found:
                return None
            readings.append(float(found[1].replace(',', '.')))
        return readings[0] if readings[0] == readings[1] else None

    @staticmethod
    def collection_label(line):
        text = normalized(line).strip()
        action = r'co\s*le\s*t\s*a\s*r?'
        if re.fullmatch(rf'\W*(?:f\W*)?{action}\W*', text):
            return True
        # The OCR can merge the key, action and resource name onto one line.
        return re.match(rf'^\W*(?:(?:od|odyle)\W+)?f\W*{action}(?!\w)', text) is not None

    def gather_action(self, image):
        if image is self.action_frame:
            return self.action_result
        self.action_frame = image
        self.action_result = self.action_template.visible(image)
        if self.action_result:
            return True
        for box in ((.39, .36, .79, .76), (.26, .26, .97, .90)):
            for line, (x, y) in self.lines(image, box, scale=2, positions=True):
                if self.collection_label(line):
                    if re.fullmatch(r'\W*f\W*co\s*le\s*t\s*ar\W*', line):
                        self.action_template.learn(image, x, y)
                    self.action_result = True
                    return True
        return False

    def collection_panel(self, image):
        return any(re.fullmatch(r'\W*coletando(?:\W*recurso)?\W*', line)
                   for line in self.lines(image, (.26, .38, .78, .83), scale=2))

    def gather_prompt(self, image):
        lines = self.lines(image, (.23, .10, .96, .84))
        name = self.od_position(image) is not None or any(
            re.fullmatch(r'\W*(odyle|od)\W*', line)
            or (self.collection_label(line) and re.search(r'\b(?:odyle|od)\b', line))
            for line in lines
        )
        return name and (any(self.collection_label(line) for line in lines) or self.gather_action(image))

    def odyle_receipts(self, image):
        lines = self.lines(image, (.01, .34, .99, .86))
        return {line for line in lines if re.search(r'\b(obteve|recebeu|adquiriu)\b.*\b(odyle|od)\b', line)}

    def resource_position(self, image, name):
        name = normalized(name)
        matches = [point for line, point in self.lines(image, (.23, .04, .77, .77), positions=True)
                   if line.strip() == name]
        return min(matches, key=lambda point: abs(point[0] - image.width / 2), default=None)

    def resource_receipts(self, image, name):
        label = re.escape(normalized(name))
        return {line for line in self.lines(image, (.01, .34, .99, .86))
                if re.search(rf'\b(?:obteve|recebeu|adquiriu)\b.*(?<!\w){label}(?!\w)', line)}

    def route_notice(self, image):
        """Return a pause reason only when the HUD names the blocking condition."""
        lines = self.lines(image, (.20, .22, .82, .80))
        joined = ' '.join(normalized(line).strip() for line in lines)
        for pattern, reason in (
                (r'\b(?:mochila|inventario)\s+(?:(?:esta|esta com o espaco)\s+)?chei[oa]\b',
                 'Mochila cheia. Libere espaço e clique em Retomar.'),
                (r'\blimite diario\b.{0,50}\b(?:coleta|atingido|alcancado)\b',
                 'Limite diário informado pelo jogo. Retome quando a coleta estiver liberada.'),
                (r'\b(?:verificacao de seguranca|confirmacao de identidade|verificacao humana|captcha)\b',
                 'O jogo solicitou verificação. Resolva no jogo e clique em Retomar.'),
                (r'\b(?:conexao com (?:o )?servidor perdida|desconectado do servidor)\b',
                 'Conexão com o jogo perdida. Volte ao personagem e clique em Retomar.')):
            if re.search(pattern, joined):
                return reason
        return None

    def reentry_stage(self, image):
        lines = [normalized(line).strip() for line in self.lines(image, (.12, .15, .90, .95))]
        text = ' '.join(lines)
        if re.search(r'\b(?:captcha|verificacao de seguranca|verificacao humana)\b', text):
            return None
        if re.search(r'\b(?:desconectad[oa]|expuls[oa])\b.{0,65}\binatividade\b', text) and 'confirmar' in text:
            return 'inatividade'
        if re.search(r'\bentrar no servidor\b', text):
            return 'servidor'
        if re.search(r'\biniciar jogo\b', text):
            return 'personagem'
        return None

    def loot_prompt(self, image):
        lines = self.lines(image, (.30, .30, .76, .80))
        return any(re.fullmatch(r'\W*f\W*(?:saquear|pilhar|recolher saque)\W*', normalized(line))
                   for line in lines)

    def load_minimap(self, profile):
        import json
        from pathlib import Path

        import cv2
        import numpy as np

        profile = Path(profile)
        config = json.loads(profile.read_text(encoding='utf-8-sig')).get('minimap_od')
        if not isinstance(config, dict):
            raise ValueError('O perfil do mapa não tem uma referência de Od no minimapa.')
        bounds, filename = config.get('bounds'), config.get('template')
        if (not isinstance(bounds, list) or len(bounds) != 4
                or any(type(value) not in (int, float) or not 0 <= value <= 1 for value in bounds)
                or not (bounds[0] < bounds[2] and bounds[1] < bounds[3])
                or not isinstance(filename, str) or Path(filename).name != filename):
            raise ValueError('A referência do minimapa está incompleta.')
        image = cv2.imdecode(
            np.frombuffer(profile.with_name(filename).read_bytes(), dtype='uint8'),
            cv2.IMREAD_GRAYSCALE,
        )
        if image is None or not 5 <= min(image.shape) <= max(image.shape) <= 96 or image.std() < 4:
            raise ValueError('A imagem de referência do ícone de Od é inválida.')
        self.minimap_od = tuple(bounds), image

    def minimap_has_od(self, image):
        import cv2
        import numpy as np

        bounds, template = self.minimap_od
        left, top, right, bottom = bounds
        box = (int(left * image.width), int(top * image.height),
               int(right * image.width), int(bottom * image.height))
        region = np.asarray(image.crop(box).convert('L'))
        for scale in (.85, 1, 1.18):
            adjusted = cv2.resize(template, None, fx=scale, fy=scale) if scale != 1 else template
            if all(size >= required for size, required in zip(region.shape, adjusted.shape)):
                scores = cv2.matchTemplate(region, adjusted, cv2.TM_CCOEFF_NORMED)
                if cv2.minMaxLoc(scores)[1] >= .85:
                    return True
        return False
