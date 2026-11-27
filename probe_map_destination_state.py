"""Somente leitura por dez segundos: compara destino do mapa e estado do personagem.
Nenhuma entrada, chamada de funcao ou escrita e enviada ao jogo.
"""
import argparse
import json
import struct
import time
from pathlib import Path
from probe_pathfind import find_pid
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry, observe_player

BASE = Path(__file__).resolve().parent
INSTANCE_WEAK_RVA = 0xF370708  # 0x90488a0: indice e serial, imagem 428019712

def resolve_manager(process, roots):
    index, serial = struct.unpack('<iI', process.read(process.base + INSTANCE_WEAK_RVA, 8))
    registry = ObjectRegistry(process, roots)
    address, actual_serial = registry.slot(index)
    if not serial or actual_serial != serial:
        raise ValueError('Referencia global mudou ou expirou.')
    registry.object(address)
    session = struct.unpack('<Q', process.read(address + 0x430, 8))[0]
    if not session:
        raise ValueError('Sessao ausente.')
    manager = struct.unpack('<Q', process.read(session + 0x40, 8))[0]
    if not manager:
        raise ValueError('Gerenciador ausente.')
    return address, session, manager

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mountain', action='store_true', help='Captura separada de destino elevado por 20 segundos.')
    args = parser.parse_args()
    duration = 20 if args.mountain else 10
    pid = find_pid()
    reader = MacroReader(BASE, pid, None)
    with reader.process(4 << 20) as process:
        if process.image_size != 428019712:
            raise SystemExit('Imagem diferente da analisada.')
        pawn = observe_player(process, reader.roots)['roles']['player']['address']
        instance, session, manager = resolve_manager(process, reader.roots)
        # Verifica que os blocos necessarios sao legiveis antes de pedir o clique.
        process.read(manager + 0x320, 0x290)
        process.read(session + 0xEB8, 0x20)
        process.read(pawn + 0x1760, 0x1E0)
    if args.mountain:
        print('>>> AGORA: clique no MAPA em um ponto ALTO da montanha que normalmente faz o personagem voar (20 segundos).', flush=True)
        print('Deixe o jogo executar a rota. A captura apenas observa; nao aciona voo nem movimento.', flush=True)
    else:
        print('>>> AGORA: clique com o botao direito em TERRENO VAZIO do mapa e deixe andar (10 segundos).', flush=True)
    started = time.monotonic()
    samples = []
    while time.monotonic() - started < duration:
        with reader.process(4 << 20) as process:
            if resolve_manager(process, reader.roots) != (instance, session, manager):
                raise ValueError('Sessao mudou durante a captura; interrompido.')
            current_pawn = observe_player(process, reader.roots)['roles']['player']['address']
            if current_pawn != pawn:
                raise ValueError('Personagem mudou durante a captura; interrompido.')
            movement = struct.unpack('<Q', process.read(pawn + 968, 8))[0]
            movement_modes = list(process.read(movement + 545, 2)) if movement else None
            samples.append({'movement_modes': movement_modes, 't': round(time.monotonic() - started, 3),
                'pawn_1760': process.read(pawn + 0x1760, 0x1E0).hex(),
                'manager_320': process.read(manager + 0x320, 0x290).hex(),
                'manager_c50': process.read(manager + 0xC50, 0x30).hex(),
                'session_eb8': process.read(session + 0xEB8, 0x20).hex()})
        time.sleep(0.2)
    out = BASE / 'native_analysis' / ('map_mountain_state.json' if args.mountain else 'map_destination_state.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({'image_size': 428019712, 'duration_seconds': duration, 'mountain': args.mountain,
        'pawn': pawn, 'manager': manager, 'samples': samples}, indent=1), encoding='utf-8')
    print('Final:', len(samples), 'amostras. Salvo em', out)

if __name__ == '__main__':
    main()
