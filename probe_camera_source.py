"""SOMENTE LEITURA: procura onde o jogo guarda o giro (yaw) da camera.
Foto 1 -> usuario gira a camera com o mouse -> foto 2 -> foto 3 (outro giro). Procura double/float que acompanhe o yaw
em controlador, PlayerCameraManager, personagem e objetos apontados por eles (1 nivel). Salva native_analysis/camera_source.json."""
import json, struct, sys, time
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry
from aion.reflection_fields import ReflectionSchema

SIZE = 0x2000; CHILD = 0x1000

def wrap(d): return (d + 180) % 360 - 180

def main():
    out = BASE / 'native_analysis' / 'camera_source.json'; res = {'read_only': True}
    reader = MacroReader(BASE, find_pid(), None)
    b = reader.bindings('Move_Forward')['frame_objects']
    with reader.process(268435456) as p:
        reg = ObjectRegistry(p, reader.roots)
        cam = ReflectionSchema(reg, max_bytes=2097152).linked(reg.object(b['controller']['address']), 'PlayerController', 'PlayerCameraManager')['address']
        roots = {'controller': b['controller']['address'], 'camera_manager': cam, 'pawn': b['pawn']['address']}
        def safe(a, n):
            try: return p.read(a, n)
            except OSError: return None
        # objetos apontados (1 nivel), fixados na 1a foto
        targets = dict(roots)
        for name, a in roots.items():
            raw = safe(a, SIZE) or b''
            for off in range(0, len(raw) - 7, 8):
                ptr = struct.unpack_from('<Q', raw, off)[0]
                if 0x1000000 <= ptr < 0x7ff000000000 and ptr % 8 == 0 and not (p.base <= ptr < p.base + p.image_size):
                    targets.setdefault('%s+0x%x' % (name, off), ptr)
        targets = dict(list(targets.items())[:4000])
        print('Objetos examinados:', len(targets), flush=True)
        def snap():
            yaw = struct.unpack('<d', p.read(cam + 0x400, 8))[0]
            return yaw, {k: safe(a, SIZE if k in roots else CHILD) for k, a in targets.items()}
        fotos = []
        for i, txt in enumerate(('Deixe a camera parada. ENTER (foto 1)',
                                 'Com o MOUSE no jogo, GIRE a camera uns 90 graus (segure o botao do mouse se precisar); confira que girou, volte aqui e ENTER (foto 2)',
                                 'GIRE de novo para outra direcao (uns 120 graus); volte aqui e ENTER (foto 3)')):
            input(txt + '...'); fotos.append(snap()); print('yaw da camera:', round(fotos[-1][0], 2), flush=True)
            if i and abs(wrap(fotos[-1][0] - fotos[-2][0])) < 20: print('  (camera quase nao girou nesta foto)')
    yaws = [f[0] for f in fotos]
    hits = []
    for k in targets:
        bufs = [f[1][k] for f in fotos]
        if any(x is None for x in bufs): continue
        n = min(len(x) for x in bufs)
        for off in range(0, n - 7, 4):
            for fmt, size in (('<d', 8), ('<f', 4)):
                if off + size > n: continue
                vals = [struct.unpack_from(fmt, x, off)[0] for x in bufs]
                if not all(v == v and abs(v) < 1e6 for v in vals): continue
                # mesmo valor do yaw (mod 360) nas 3 fotos, ou mesma variacao
                same = all(abs(wrap(v - y)) < 0.6 for v, y in zip(vals, yaws))
                delta = all(abs(wrap((vals[i] - vals[0]) - (yaws[i] - yaws[0]))) < 0.6 for i in (1, 2)) and abs(wrap(yaws[2]-yaws[0])) > 20
                if same or delta:
                    hits.append({'obj': k, 'addr': targets[k], 'off': off, 'fmt': fmt, 'vals': [round(v, 3) for v in vals], 'igual': same})
    res.update(yaws=yaws, hits=hits, targets={k: v for k, v in targets.items()})
    print('Candidatos:', len(hits))
    for h in hits[:40]: print(h)
    out.write_text(json.dumps(res, indent=1), 'utf-8'); print('Salvo em', out)

if __name__ == '__main__':
    main()
