"""Somente leitura: grava bytes brutos do pawn local e seu CharacterMovement para comparar estados (voo x terra)."""
import argparse
import struct
from pathlib import Path
from aion.macro_reader import MacroReader
from aion.native_player import observe_player, ObjectRegistry


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pid', type=int, required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    r = MacroReader(Path(__file__).resolve().parent, a.pid, None)
    with r.process(33554432) as p:
        pl = observe_player(p, r.roots)
        reg = ObjectRegistry(p, r.roots)
        pawn = reg.object(pl['roles']['player']['address'])
        comp = reg.object(struct.unpack('<Q', p.read(pawn['address'] + 968, 8))[0])
        Path(a.out).with_suffix('.comp.bin').write_bytes(p.read(comp['address'], min(comp['class_size'], 8192)))
        Path(a.out).with_suffix('.pawn.bin').write_bytes(p.read(pawn['address'], min(pawn['class_size'], 8192)))
        print('comp', comp['class_name'], comp['class_size'], 'pawn', pawn['class_name'], pawn['class_size'])


if __name__ == '__main__':
    main()
