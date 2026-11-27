"""Diagnóstico somente leitura: procura as assinaturas de mochila/inventário/interação na memória viva,
em uma janela de ±4 MiB ao redor do RVA antigo (limite máximo já usado pelo projeto).
Nenhuma ação é enviada ao jogo."""
import argparse
import json
import re
from pathlib import Path
from aion.macro_reader import MacroReader

BASE = Path(__file__).resolve().parent
WINDOW = 4194304
STEP = 1048576


def pattern(template):
    raw = bytes.fromhex(template['expected'])
    pos = 0
    out = b''
    for a, b in sorted(tuple(p) for p in template.get('operands', [])):
        out += re.escape(raw[pos:a]) + b'.' * (b - a)
        pos = b
    return re.compile(out + re.escape(raw[pos:]), re.S), len(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--file', default='bag_code_templates.json')
    args = parser.parse_args()
    templates = json.loads((BASE / args.file).read_text('utf-8'))
    reader = MacroReader(BASE, args.pid, None)
    with reader.process(33554432) as process:
        for template in templates[:3]:
            regex, size = pattern(template)
            old = template['old_rva']
            found = []
            low = max(0, old - WINDOW)
            for start in range(low, old + WINDOW, STEP):
                try:
                    chunk = process.read(process.base + start, STEP + size)
                except Exception:
                    continue
                found += [start + m.start() for m in regex.finditer(chunk)]
            print(template['name'], 'old_rva', hex(old), 'achados', [hex(x) for x in sorted(set(found))])


if __name__ == '__main__':
    main()
