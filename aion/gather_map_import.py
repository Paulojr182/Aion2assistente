"""Prepare a local map reference from a Gatherion Verteron route snapshot."""
import json
import math
from pathlib import Path
from statistics import median

from PIL import Image, ImageStat

from .map_calibration import MapCalibration, align_catalog_points


def prepare_verteron_map(installation):
    root = Path(installation)
    snapshot = json.loads((root / 'nodes' / 'map-1.json').read_text(encoding='utf-8-sig'))
    saved = json.loads((root / 'nodes' / 'nodes.json').read_text(encoding='utf-8-sig'))
    regions = {region['id']: region['name'] for region in saved['regions']}
    pixels = {int(node): (point['X'], point['Y']) for node, point in snapshot['nodes'].items()}
    route_nodes = [node for node in saved['nodes'] if node['id'] in pixels]
    screens = {node['screen'] for node in route_nodes}
    if len(screens) != 1 or {regions.get(node['region']) for node in route_nodes} != {'Verteron'}:
        raise ValueError('Use uma captura de mapa de Verteron com resolução única.')
    width, height = map(int, screens.pop().split('x'))
    if (width, height) != (2560, 1440):
        raise ValueError('Esta importação foi calibrada para capturas do Gatherion em 2560 × 1440.')
    with Image.open(root / 'nodes' / 'map-1.png') as image:
        crop = image.convert('L')
    offset_x, offset_y = width - crop.width, height - crop.height
    player = snapshot['player']
    if (min(offset_x, offset_y) < 0 or abs(player['X'] + offset_x - width / 2) > 45
            or abs(player['Y'] + offset_y - height / 2) > 45):
        raise ValueError('A captura não está centralizada no personagem.')

    catalog = json.loads((root / 'questlog' / 'markers.json').read_text(encoding='utf-8-sig'))
    world = {(point[0], -point[1]) for row in catalog['result']['data']
             if row.get('name') == 'Odyle' and row.get('mapWorldId') == '1010'
             for point in row['coordinates'] if len(point) >= 2}
    if len(pixels) < 12 or not world:
        raise ValueError('A captura precisa conter uma rota de Odyle importada em Verteron.')
    scale = 181
    # Find an approximate origin from a sampled portion of the route, then
    # require agreement over the complete constellation of recorded nodes.
    first = next(iter(pixels.values()))
    cells = {(round(x / 450), round(y / 450)) for x, y in world}
    samples = [((x - first[0]) * scale, (y - first[1]) * scale)
               for x, y in list(pixels.values())[::3]]

    def rank(candidate):
        x, y = candidate
        return sum((round((x + dx) / 450), round((y + dy) / 450)) in cells for dx, dy in samples)

    origin_x, origin_y = max(sorted(world), key=rank)
    matches, origin = align_catalog_points(pixels, world, scale,
                                            (origin_x - first[0] * scale, origin_y - first[1] * scale))
    residual = median(math.dist(point, tuple(v * scale + shift
                                            for v, shift in zip(pixels[node], origin)))
                      for node, point in matches.items())
    if residual > scale * 1.5:
        raise ValueError('Os marcadores não alinham com precisão suficiente.')

    reference = Image.new('L', (width, height))
    reference.paste(crop, (offset_x, offset_y))
    patches = [(x + offset_x, y + offset_y, x2 + offset_x, y2 + offset_y)
               for x, y, x2, y2 in ((600, 380, 720, 495), (1450, 435, 1570, 550), (1030, 850, 1150, 965))]
    landmarks = [
        ((origin[0] + x * scale, origin[1] + y * scale), (x + offset_x, y + offset_y))
        for x, y in ((600, 350), (1500, 450), (1000, 950))
    ]
    # Exclude the left list, top tabs, and buttons along the right/bottom.
    bounds = (410, 190, width - 100, height - 100)
    MapCalibration.fit(reference.size, landmarks, bounds)
    if any(ImageStat.Stat(reference.crop(box)).stddev[0] < 12 for box in patches):
        raise ValueError('A imagem não tem referências de terreno suficientes.')
    aerial = sorted({tuple(round(axis, 1) for axis in matches[node['id']])
                     for node in route_nodes if node.get('sky') is True and node['id'] in matches})
    return reference, {'aerial_odyle': aerial, 'landmarks': landmarks, 'click_bounds': bounds, 'patches': patches,
                       'zoom_levels': [1.12], 'map': 'Verteron'}, len(matches)
