"""Leitura somente leitura do estado atual (missões, mochila, inventário). Nenhuma ação é enviada ao jogo."""
import argparse
import json
from pathlib import Path
from aion.macro_reader import MacroReader


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--output', default='native_analysis/read_state_current.json')
    args = parser.parse_args()
    reader = MacroReader(Path(__file__).resolve().parent, args.pid, None)
    result = {'game_actions_executed': False}
    for name in ('bag_state', 'quests', 'inventory'):
        try:
            result[name] = getattr(reader, name)()
        except Exception as exc:  # registra a falha sem interromper as demais leituras
            result[name] = {'ok': False, 'error_type': type(exc).__name__, 'error': str(exc)}
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), 'utf-8')
    print(json.dumps({k: (v.get('stage') or v.get('error_type') or 'ok') if isinstance(v, dict) else v
                      for k, v in result.items()}, ensure_ascii=False))


if __name__ == '__main__':
    main()
