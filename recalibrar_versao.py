"""Somente leitura: confere todas as assinaturas após atualização do jogo.

Para cada *_templates.json procura o padrão (operandos relativos mascarados)
numa janela de ±32 MiB ao redor do RVA antigo e relata o novo RVA.
Também captura o perfil do macro para native_analysis/macro_state_new.json.
Nenhuma ação é enviada ao jogo e nenhum perfil em uso é sobrescrito.
"""
import glob, json, re, subprocess, sys, traceback
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from probe_pathfind import find_pid
from aion.native_memory import ReadOnlyProcess

IMAGE = r'C:\Program Files (x86)\Steam\steamapps\common\AION2\Aion2\Binaries\Win64\AION2.exe'
OUT = BASE / 'native_analysis' / 'recalibracao_versao.json'
WINDOW = 32 * 1048576
STEP = 4 * 1048576


def pattern(t):
    raw = bytes.fromhex(t['expected']); pos = 0; out = b''
    for a, b in sorted(tuple(p) for p in t.get('operands', [])):
        out += re.escape(raw[pos:a]) + b'.' * (b - a); pos = b
    return re.compile(out + re.escape(raw[pos:]), re.S), len(raw)


def templates():
    for f in sorted(glob.glob(str(BASE / '*templates*.json'))):
        d = json.loads(Path(f).read_text('utf-8'))
        items = d if isinstance(d, list) else d.get('templates', [])
        for t in items:
            if isinstance(t, dict) and 'old_rva' in t and 'expected' in t:
                yield Path(f).name, t


def main():
    pid = int(sys.argv[1]) if len(sys.argv) > 1 else find_pid()
    report = {'pid': pid, 'game_actions_executed': False, 'templates': []}
    with ReadOnlyProcess(pid, IMAGE, max_bytes=1 << 31) as p:
        report['image_size'] = p.image_size
        print('Tamanho da imagem:', p.image_size)
        cache = {}
        def chunk(start):
            if start not in cache:
                try: cache[start] = p.read(p.base + start, STEP + 4096)
                except Exception:
                    parts = []
                    for off in range(0, STEP + 4096, 65536):
                        try: parts.append(p.read(p.base + start + off, min(65536, STEP + 4096 - off)))
                        except Exception: parts.append(bytes(1) * min(65536, STEP + 4096 - off))
                    cache[start] = b''.join(parts)
            return cache[start]
        for name, t in templates():
            rx, size = pattern(t); old = t['old_rva']; found = []
            lo = max(0, (old - WINDOW) // STEP * STEP)
            hi = min(p.image_size - size, old + WINDOW)
            for start in range(lo, hi, STEP):
                for m in rx.finditer(chunk(start)):
                    rva = start + m.start()
                    if m.start() < STEP and rva not in found: found.append(rva)
            row = {'file': name, 'name': t.get('name'), 'old_rva': old, 'found': found[:5],
                   'delta': (found[0] - old) if len(found) == 1 else None}
            report['templates'].append(row)
            print(f"{name:34} {str(t.get('name'))[:40]:40} achados={len(found)} delta={row['delta']}")
    try:
        r = subprocess.run([sys.executable, '-X', 'utf8', str(BASE / 'capture_macro_state_profile.py'),
                            '--pid', str(pid), '--image', IMAGE,
                            '--output', str(BASE / 'native_analysis' / 'macro_state_new.json')],
                           capture_output=True, text=True, timeout=600)
        report['macro_capture'] = {'returncode': r.returncode, 'stdout': r.stdout[-2000:], 'stderr': r.stderr[-4000:]}
        print('Captura do perfil do macro:', 'OK' if r.returncode == 0 else 'FALHOU')
    except Exception:
        report['macro_capture'] = {'error': traceback.format_exc()}
    OUT.write_text(json.dumps(report, indent=1), 'utf-8')
    print('Salvo em', OUT)


if __name__ == '__main__':
    main()
