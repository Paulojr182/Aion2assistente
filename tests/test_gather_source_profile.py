import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from aion.native_gather_sources import recover_gather_source_profile, REQUIRED_GATHER_SOURCE_ANCHORS
from aion.native_u32_table import TableReadError
from aion.metadata_templates import MetadataRecoveryError


class GatherProfileRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.memory=bytearray(0x40000)
        self.definitions=[]
        self.base=0x140000000
        for index,name in enumerate(REQUIRED_GATHER_SOURCE_ANCHORS):
            rva=100+index*100
            target=0x2000 if index==3 else 0x1000
            code=b'\xe8'+struct.pack('<i',target-rva-5)+b'\x90'
            self.memory[rva:rva+len(code)]=code
            self.definitions.append({'name':name,'old_rva':rva,'expected':code.hex(),
                                     'operands':[[1,5]],'radius':0})
        for rva,root,vtable in ((0x1000,0x30000,0x31000),(0x2000,0x32000,0x33000)):
            code=bytearray()
            def emit(opcode,target):
                code.extend(opcode+struct.pack('<i',target-(rva+len(code)+len(opcode)+4)))
            emit(b'\x48\x8d\x1d',root)
            emit(b'\x48\x8d\x05',vtable)
            emit(b'\x48\x89\x05',root)
            code.extend(b'\xc3')
            self.memory[rva:rva+1024]=code+b'\xcc'*(1024-len(code))
        self.process=SimpleNamespace(base=self.base,session='new-session',image_size=len(self.memory),read=self.read)

    def read(self,address,size):
        rva=address-self.base
        return bytes(self.memory[rva:rva+size])

    def recover(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder,'activity_code_templates.json').write_text(json.dumps(self.definitions),encoding='utf-8')
            return recover_gather_source_profile(self.process,folder)

    def test_new_session_recovers_tables_without_saved_live_reports(self):
        profile=self.recover()
        self.assertEqual(profile.session,'new-session')
        self.assertEqual(profile.tables['gather_sources']['root_rva'],0x30000)
        self.assertEqual(profile.tables['environment_definitions']['vtable_rva'],0x33000)

    def test_accessor_change_during_recovery_is_rejected(self):
        calls=0
        def read(address,size):
            nonlocal calls
            raw=self.read(address,size)
            if address==self.base+0x1000 and size==1024:
                calls+=1
                if calls>1:return bytes(size)
            return raw
        self.process.read=read
        with self.assertRaises(TableReadError):self.recover()

    def test_missing_required_signature_is_rejected(self):
        self.definitions.pop()
        with self.assertRaises(MetadataRecoveryError):self.recover()
