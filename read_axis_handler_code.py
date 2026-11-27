"""Read-only dump of the shared axis input handler code; never invokes or writes to the game."""
import argparse
import json
from pathlib import Path
from aion.macro_reader import MacroReader

RECORDED_SESSION = '26728:134386264208502233:140000000'
# (name, rva, length) - fixed, reviewed ranges from movement_axis_bindings_current.json
REGIONS = (('axis_method', 0x8F14E20, 3072), ('call_907aed0', 0x907AED0, 256),
           ('call_965e640', 0x965E640, 256), ('call_8ce5b50', 0x8CE5B50, 256),
           ('notify_8f23580', 0x8F23580, 1536), ('instance_965e450', 0x965E450, 512),
           ('store_8f16850', 0x8F16850, 1024), ('remove_8f29690', 0x8F29690, 512))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = {'game_actions_executed': False, 'dispatch_approved': False, 'native_code_validated': False, 'regions': {}}
    try:
        reader = MacroReader(Path(__file__).resolve().parent, args.pid, None)
        with reader.process(8388608) as process:
            result['session'] = process.session
            result['module_base'] = process.base
            result['session_matches_capture'] = process.session == RECORDED_SESSION
            if not result['session_matches_capture']:
                raise RuntimeError('Sessão diferente da captura de bindings; capture novamente.')
            for name, rva, length in REGIONS:
                if not 0 <= rva <= process.image_size - length:
                    raise RuntimeError('Região fora da imagem.')
                result['regions'][name] = {'rva': rva, 'bytes': process.read(process.base + rva, length).hex()}
    except (OSError, ValueError, RuntimeError) as exc:
        result['error'] = str(exc)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf8')
    print(json.dumps({'regions': list(result['regions']), 'error': result.get('error')}, ensure_ascii=True))


if __name__ == '__main__':
    main()
