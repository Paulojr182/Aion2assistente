import json
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from aion.native_bag import observe_bag_state,recover_bag_code,linked_bag_accessors
from aion.bag_capacity import accessor_root
from aion.inventory_records import InventoryReadError
from aion.metadata_templates import MetadataRecoveryError


class NativeBagTests(unittest.TestCase):
    def setUp(self):
        self.base=Path(__file__).resolve().parents[1]
        definitions=json.loads((self.base/'bag_code_templates.json').read_text('utf-8'))
        self.anchors=tuple((d['name'],d['old_rva'],bytes.fromhex(d['expected'])) for d in definitions)
        self.code={0x140000000+rva:raw for _,rva,raw in self.anchors}
        self.process=SimpleNamespace(base=0x140000000,image_size=427864064,session='s:1',
                                     read=lambda address,size:self.code[address])
        self.session={'address':0x10000,'index':1,'serial':2,'class_name':'AionCharSession','class_size':38392}
        self.game={'address':0x20000,'index':3,'serial':4}
        self.system={'address':0x30000,'class_name':'ItemSystem','class_size':1560}
        self.pawn={'address':0x40000,'index':5,'serial':6}
        self.player={'player_present':True,'roles':{'session':self.session,'game_instance':self.game,'player':self.pawn}}
        self.registry=Mock()
        self.registry.object.side_effect=lambda address:self.session if address==0x10000 else self.game
        self.schema=Mock()
        self.schema.linked.side_effect=lambda obj,owner,name,*args:self.session if name=='CharSession' else self.system
        self.memory={}
        self.schema.read.side_effect=lambda address,size:bytes(self.memory[address+i] for i in range(size))
        indexed={name:(rva,raw) for name,rva,raw in self.anchors}
        config=accessor_root(*indexed['controls.bag_config_accessor'],self.process.image_size)+self.process.base
        table=accessor_root(*indexed['controls.bag_table_accessor'],self.process.image_size)+self.process.base
        for address,fmt,values in ((0x30000+32,'<Q',(0x10000,)),(0x10000+1872,'<BB',(2,1)),
            (config+528,'<II',(5,8)),(table+96,'<Qii',(0x50000,1,1)),
            (0x50000,'<QQ',(0x60000,0x70000)),(0x70008,'<i',(1,)),(0x60010,'<H',(10,))):
            self.write(address,fmt,*values)

    def write(self,address,fmt,*values):
        self.memory.update((address+i,value) for i,value in enumerate(struct.pack(fmt,*values)))

    def observe(self):
        with patch('aion.native_bag.observe_player',return_value=self.player), \
             patch('aion.native_bag.ObjectRegistry',return_value=self.registry), \
             patch('aion.native_bag.ReflectionSchema',return_value=self.schema):
            return observe_bag_state(self.process,{},self.base,self.anchors)

    def test_capacity_is_observed_without_inventing_free_slots_or_storage_roles(self):
        report=self.observe()
        self.assertEqual(report['capacity'],64)
        self.assertTrue(report['inventory_capacity_observed'])
        self.assertFalse(report['storage_roles_classified'])
        self.assertNotIn('free_slots',report)
        self.assertFalse(report['game_actions_executed'])
        self.assertEqual(report['character_session_identity'],(1,2))

    def test_other_system_owner_is_rejected(self):
        self.write(0x30000+32,'<Q',0x99999)
        with self.assertRaises(InventoryReadError):self.observe()

    def test_game_session_change_is_rejected(self):
        self.schema.linked.side_effect=lambda *args:None
        with self.assertRaises(InventoryReadError):self.observe()

    def test_code_change_during_read_is_rejected(self):
        self.schema.verify.side_effect=lambda:self.code.update({next(iter(self.code)):b'changed'})
        with self.assertRaises(MetadataRecoveryError):self.observe()

    def test_missing_code_prevents_private_field_reads(self):
        self.process.read=lambda address,size:bytes(size)
        with self.assertRaises(MetadataRecoveryError):self.observe()
        self.schema.read.assert_not_called()

    def test_recovery_follows_caller_despite_duplicate_accessor(self):
        segments=dict(self.code)
        name,rva,raw=self.anchors[1]
        segments[self.process.base+rva+4096]=raw
        def read(address,size):
            result=bytearray(size)
            for start,data in segments.items():
                low=max(start,address);high=min(start+len(data),address+size)
                if low<high:result[low-address:high-address]=data[low-start:high-start]
            return bytes(result)
        self.process.read=read
        self.assertEqual(recover_bag_code(self.process,self.base),self.anchors)

    def test_disagreeing_calls_are_rejected(self):
        definitions=json.loads((self.base/'bag_code_templates.json').read_text('utf-8'))
        body=definitions[0];target=definitions[1]['old_rva']
        raw=bytearray.fromhex(body['expected'])
        offsets=[offset for offset,end in body['operands']
                 if body['old_rva']+end+struct.unpack_from('<i',raw,offset)[0]==target]
        self.assertEqual(len(offsets),2)
        offset=offsets[0]
        struct.pack_into('<i',raw,offset,struct.unpack_from('<i',raw,offset)[0]+16)
        anchors=((body['name'],body['old_rva'],bytes(raw)),)+self.anchors[1:]
        with self.assertRaises(InventoryReadError):linked_bag_accessors(definitions,anchors)

    def test_unrelated_cached_accessor_prevents_private_reads(self):
        anchors=list(self.anchors)
        name,rva,raw=anchors[1];anchors[1]=(name,rva+4096,raw)
        self.code[self.process.base+rva+4096]=raw
        with patch('aion.native_bag.observe_player') as player:
            with self.assertRaises(InventoryReadError):
                observe_bag_state(self.process,{},self.base,anchors)
            player.assert_not_called()
