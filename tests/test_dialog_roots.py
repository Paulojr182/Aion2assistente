import struct
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from aion.native_target import dialog_roots


class DialogRootNameTests(unittest.TestCase):
    def setUp(self):
        self.schema=Mock();self.registry=Mock();self.registry.process=SimpleNamespace(read=Mock())
        self.ui={'address':0x10000,'class_name':'AionUISystem'}
        self.root={'address':0xa0000}
        self.schema.linked.side_effect=lambda obj,owner,name:self.ui if name=='UISystem' else self.root
        self.field=SimpleNamespace(address=0x20000,kind='MapProperty',count=1,stride=80,
            type_id=70368744177664,cast_flags=70368744210433,offset=100)
        self.schema.field.return_value=self.field
        self.memory={}
        self.memory[(0x20000+112,48)]=struct.pack('<QQ6I',0x30000,0x40000,16,24,28,32,8,32)+bytes(8)
        for addr,typ,stride,offset in ((0x30000,0x50000,12,0),(0x40000,0x60000,8,16)):
            raw=bytearray(72);struct.pack_into('<QQ',raw,8,typ,0x20000)
            struct.pack_into('<ii',raw,48,1,stride);struct.pack_into('<i',raw,68,offset)
            self.memory[(addr,72)]=bytes(raw)
        self.memory[(0x30000+112,8)]=struct.pack('<Q',0x70000)
        self.memory[(0x40000+112,8)]=struct.pack('<Q',0x80000)
        raw=bytearray(96);struct.pack_into('<II',raw,24,1,0);struct.pack_into('<i',raw,88,12)
        self.memory[(0x70000,96)]=bytes(raw)
        self.schema.read.side_effect=lambda address,size:self.memory[(address,size)]
        self.schema.type_info.side_effect=lambda address:('StructProperty',1048576,1081345) if address==0x50000 else ('ObjectProperty',65536,67207169)
        self.schema.name.side_effect=lambda raw:({1:'DialogKey',2:'HUD_LowLayer',3:'Other'}[struct.unpack_from('<I',raw)[0]],struct.unpack_from('<I',raw,4)[0])
        self.registry.object.side_effect=lambda address:({'address':address,'class_name':'ScriptStruct'} if address==0x70000 else {'address':address})
        self.registry.class_info.return_value={'name':'AionDialog'}
        self.registry.ancestry.side_effect=lambda obj:[{'name':'AionDialogWidget_HUD' if obj is self.root else 'AionDialog'}]
        self.entries=[(struct.pack('<III',2,0,0),0x90000)]

    def test_named_hud_filter_survives_dialogkey_metadata_validation(self):
        with patch('aion.native_target.read_dialog_map',return_value=self.entries):
            self.assertEqual(dialog_roots(self.registry,self.schema,{},'HUD_LowLayer'),[self.root])

    def test_default_hud_filter_does_not_become_dialogkey_name(self):
        with patch('aion.native_target.read_dialog_map',return_value=self.entries):
            self.assertEqual(dialog_roots(self.registry,self.schema,{}),[self.root])

    def test_other_dialog_name_does_not_match_requested_hud(self):
        self.entries=[(struct.pack('<III',3,0,0),0x90000)]
        with patch('aion.native_target.read_dialog_map',return_value=self.entries):
            self.assertEqual(dialog_roots(self.registry,self.schema,{},'HUD_LowLayer'),[])
