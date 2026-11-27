"""Decode original module constants without executing the original binary."""
import argparse
import json
from pathlib import Path
import sys
from aion.constant_blob import ConstantBlob

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / 'analysis_deps'))
import pefile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('modules', nargs='+')
    args = parser.parse_args()
    data = args.image.read_bytes()
    pe = pefile.PE(data=data, fast_load=True)
    output = {}
    for name in args.modules:
        marker = b'.' + name.encode('ascii') + b'\0'
        start = data.find(marker)
        if start < 0 or data.find(marker, start + 1) >= 0:
            raise ValueError('Module marker absent or ambiguous: ' + name)
        offset = start + len(marker)
        size = int.from_bytes(data[offset:offset + 4], 'little')
        raw = data[offset + 4:offset + 4 + size]
        output[name] = {'record_rva': pe.get_rva_from_offset(start),
                        'constants': ConstantBlob(raw).decode()}
    print(json.dumps(output, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
