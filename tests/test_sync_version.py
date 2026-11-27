import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
import sincronizar_versao as sv
import aion.game_image as gi

class SyncTests(unittest.TestCase):
    def test_headers_have_native_signatures(self):
        names = {s['name']: s for s in sv.header_signatures()}
        for n in ('move_to_location', 'macro_start_state', 'map_position_start'):
            self.assertIn(n, names); self.assertFalse(names[n].get('data_global'))
        self.assertTrue(names['stop_reason_global']['data_global'])

    def test_masked_regex_finds_moved_code(self):
        sig = {'raw': bytes.fromhex('4889e8aabbccdd90c3'), 'wild': {3, 4, 5, 6}}
        blob = b'\x00' * 50 + bytes.fromhex('4889e811223344') + b'\x90\xc3' + b'\x00' * 10
        self.assertEqual(sv.regex(sig).search(blob).start(), 50)

    def test_mouse_gate_signature_derives_global(self):
        sig = next(s for s in sv.json_signatures() if s['name'] == 'mouse_gate_handler')
        d = sig['derive']['mouse_gate_global']
        raw = sig['raw']; disp = int.from_bytes(raw[d['disp_at']:d['disp_at'] + 4], 'little', signed=True)
        self.assertEqual(sig['old_rva'] + d['end'] + disp, 0xEFCC008)

    def test_game_offset_reads_file_and_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp) / 'native'; native.mkdir()
            (native / 'game_offsets.txt').write_text('# x\nmouse_gate_global_rva=123\n', 'ascii')
            fake = Path(tmp) / 'aion' / 'game_image.py'
            with patch.object(gi, '__file__', str(fake)):
                self.assertEqual(gi.game_offset('mouse_gate_global_rva', 9), 123)
                self.assertEqual(gi.game_offset('nada', 9), 9)


class EssentialTests(unittest.TestCase):
    def test_only_dll_macro_and_mouse_signatures_block(self):
        self.assertTrue(sv.essential({'source': 'auto_move_fingerprints.h'}))
        self.assertTrue(sv.essential({'source': 'macro_state_templates.json'}))
        self.assertTrue(sv.essential({'source': 'input_gate_templates.json'}))
        self.assertFalse(sv.essential({'source': 'metadata_templates.json'}))   # o bot reencontra sozinho

class LegacySyncRegressionTests(unittest.TestCase):
    def run_sync(self, missing_name):
        import json
        from contextlib import nullcontext
        from unittest.mock import MagicMock
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp); (base/'native').mkdir(); (base/'data').mkdir()
            (base/'macro_state_templates.json').write_text('{"image_size": 64}')
            sigs = [
                {'source': 'auto_move_fingerprints.h', 'name': 'stop_move', 'old_rva': 8, 'raw': b'\xaa\xbb', 'wild': set()},
                {'source': 'internal_action_fingerprints.h', 'name': 'macro_stop_state', 'old_rva': 16, 'raw': b'\xcc\xdd', 'wild': set()},
                {'source': 'auto_move_fingerprints.h', 'name': 'stop_reason_global', 'old_rva': 32, 'data_global': True}]
            memory = bytearray(64)
            for sig in sigs:
                if 'raw' in sig and sig['name'] != missing_name:
                    memory[sig['old_rva']:sig['old_rva']+2] = sig['raw']
            process = MagicMock(base=0, image_size=64)
            process.read.side_effect = lambda address, count: bytes(memory[address:address+count])
            with patch.multiple(sv, BASE=base, OFFSETS=base/'native/game_offsets.txt', RESULT=base/'data/sync_result.json', STEP=32, WINDOW=64), patch.object(sv, 'header_signatures', return_value=sigs), patch.object(sv, 'json_signatures', return_value=[]), patch.object(sv, 'ReadOnlyProcess', return_value=nullcontext(process)), patch.object(sv, 'image_path', return_value=Path('AION2.exe')), patch.object(sv.sys, 'argv', ['sync', '123']):
                code = sv.main()
            result = json.loads((base/'data/sync_result.json').read_text())
            offsets = base/'native/game_offsets.txt'
            return code, result, offsets.read_text() if offsets.exists() else None

    def test_missing_legacy_stop_disables_it_without_blocking_current_features(self):
        code, result, offsets = self.run_sync('stop_move')
        self.assertEqual(code, 0)
        self.assertEqual(result['disabled_native'], ['stop_move'])
        self.assertIn('stop_move_rva=0\n', offsets)
        self.assertIn('stop_reason_global_rva=0\n', offsets)
        self.assertIn('macro_stop_state_rva=16\n', offsets)

    def test_missing_macro_still_blocks_without_writing_offsets(self):
        code, result, offsets = self.run_sync('macro_stop_state')
        self.assertEqual(code, 1)
        self.assertFalse(result['ok'])
        self.assertIsNone(offsets)
