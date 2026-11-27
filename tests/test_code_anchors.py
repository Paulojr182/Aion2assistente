import unittest
from aion.code_anchors import recover_code_anchors, verify_code_anchors, validate_captured_anchors
from types import SimpleNamespace
from aion.metadata_templates import InstructionTemplate, MetadataRecoveryError


class CodeAnchorTests(unittest.TestCase):
    def test_saved_evidence_is_checked_against_source_not_just_itself(self):
        process=SimpleNamespace(base=0x10000,image_size=1024,session='s:1',read=lambda p,n:b'ABC'[:n])
        definition={'name':'test','old_rva':10,'expected':'414243','operands':[]}
        record={'name':'test','matches':1,'rva':10,'current':'414243'}
        records=[record,{'session':'s:1'}]
        self.assertEqual(validate_captured_anchors(process,records,[definition],('test',)),(('test',10,b'ABC'),))
        record['current']='444546'
        process.read=lambda p,n:b'DEF'[:n]
        with self.assertRaises(MetadataRecoveryError):
            validate_captured_anchors(process,records,[definition],('test',))

    def test_saved_evidence_rejects_duplicate_empty_or_wrong_session_anchors(self):
        process=SimpleNamespace(base=0,image_size=1024,session='s:1',read=lambda p,n:b'ABC'[:n])
        definition={'name':'test','old_rva':10,'expected':'414243','operands':[]}
        record={'name':'test','matches':1,'rva':10,'current':'414243'}
        variants=([record,record,{'session':'s:1'}], [record,{'session':'s:2'}],
                  [{**record,'current':''},{'session':'s:1'}],
                  [{**record,'rva':-1},{'session':'s:1'}])
        for records in variants:
            with self.subTest(records=records), self.assertRaises(MetadataRecoveryError):
                validate_captured_anchors(process,records,[definition],('test',))

    def test_matches_across_chunks_and_rechecks(self):
        raw = bytearray(1024)
        raw[254:260] = b'ABCDEF'
        template = InstructionTemplate('test', 256, b'ABCDEF', (), 100)
        read = lambda rva, size: bytes(raw[rva:rva+size])
        anchors = recover_code_anchors(read, len(raw), (template,), page_size=256)
        self.assertEqual(anchors, (('test', 254, b'ABCDEF'),))
        verify_code_anchors(read, anchors)
        raw[254] = 0
        with self.assertRaises(MetadataRecoveryError):verify_code_anchors(read, anchors)

    def test_signature_larger_than_chunk(self):
        raw = b'\0'*100+b'A'*699+b'B'+b'\0'*100
        template = InstructionTemplate('large', 100, b'A'*699+b'B', (), 50)
        anchors = recover_code_anchors(lambda p,n: raw[p:p+n], len(raw), (template,), page_size=256)
        self.assertEqual(anchors[0][1], 100)

    def test_ambiguity_and_budget_are_rejected(self):
        raw = b'ABAB'+bytes(1020)
        template = InstructionTemplate('test', 0, b'AB', (), 100)
        for budget in (10, 1000):
            with self.subTest(budget=budget), self.assertRaises(MetadataRecoveryError):
                recover_code_anchors(lambda p,n: raw[p:p+n],len(raw),(template,),max_bytes=budget)

    def test_unreadable_chunk_does_not_bridge_a_gap(self):
        raw = bytes(255)+b'A'+bytes(256)+b'B'+bytes(255)
        def read(rva, size):
            if rva == 256:raise OSError('unreadable')
            return raw[rva:rva+size]
        template = InstructionTemplate('test', 0, b'AB', (), 700)
        with self.assertRaises(MetadataRecoveryError):
            recover_code_anchors(read,len(raw),(template,),page_size=256)

    def test_incomplete_read_is_rejected(self):
        template = InstructionTemplate('test', 0, b'AB', (), 0)
        with self.assertRaises(MetadataRecoveryError):
            recover_code_anchors(lambda p,n: b'A',100,(template,))

    def test_unaligned_window_does_not_hide_code_beside_unreadable_page(self):
        raw=bytearray(12288);raw[5500:5503]=b'ABC'
        calls=[]
        def read(rva,size):
            calls.append((rva,size))
            if rva<4096:raise OSError(299,'partial copy')
            return bytes(raw[rva:rva+size])
        template=InstructionTemplate('adjacent-page',5000,b'ABC',(),1000)
        anchors=recover_code_anchors(read,len(raw),(template,))
        self.assertEqual(anchors,(('adjacent-page',5500,b'ABC'),))
        self.assertIn((4096,1907),calls)
        self.assertNotIn((4000,2003),calls)
