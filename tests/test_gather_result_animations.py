import struct
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from aion.native_gather_progress import read_gather_result_animations,SEQUENCE_GETTER_BYTES
from aion.reflection_fields import ReflectionError


class NativeGatherAnimationResultTests(unittest.TestCase):
    def setUp(self):
        self.memory={};self.schema=Mock();self.widget={'address':0x10000}
        self.success={'class_name':'WidgetAnimation','index':1,'serial':2}
        self.failure={'class_name':'WidgetAnimation','index':3,'serial':4}
        self.player={'address':0x20000,'class_name':'UMGSequencePlayer','class_size':832}
        self.animation=self.success
        self.field=SimpleNamespace(address=0x30000,kind='ArrayProperty',offset=544,count=1,stride=16,
            type_id=2097152,cast_flags=2129921)
        self.schema.field.side_effect=lambda obj,owner,name:self.field if name=='ActiveSequencePlayers' else SimpleNamespace(
            kind='ObjectProperty',count=1,stride=8,number=0,offset=544)
        self.schema.linked.side_effect=lambda obj,owner,name,*args:(
            self.success if name=='Anim_CompleteSuccess' else self.failure if name=='Anim_CompleteFail' else self.animation)
        self.schema.registry.class_info.return_value={'name':'UMGSequencePlayer'}
        self.schema.registry.object.return_value=self.player
        self.schema.type_info.return_value=('ObjectProperty',9007199254740992,9007199321948161)
        self.schema.read.side_effect=lambda address,size:bytes(self.memory[address+i] for i in range(size))
        self.write(self.field.address+112,struct.pack('<QQ',0,0x40000))
        raw=bytearray(72);struct.pack_into('<QQ',raw,8,0x50000,self.field.address);struct.pack_into('<ii',raw,48,1,8)
        self.write(0x40000,raw);self.write(0x40000+112,struct.pack('<Q',0x60000))
        self.write(self.widget['address']+544,struct.pack('<Qii',0x70000,1,1))
        self.write(0x70000,struct.pack('<Q',self.player['address']))
        self.write(self.player['address']+813,b'\0')
        self.write(self.player['address']+40,struct.pack('<Q',0x80000))
        self.write(0x80000+64,struct.pack('<Q',0x90000));self.write(0x90000,SEQUENCE_GETTER_BYTES)
        self.write(self.player['address']+748,struct.pack('<I',1))

    def write(self,address,raw):self.memory.update((address+i,value) for i,value in enumerate(raw))
    def read(self):return read_gather_result_animations(self.schema,self.widget)

    def test_playing_success_animation_is_distinct_from_failure(self):
        self.assertEqual(self.read(),(True,False))
        self.animation=self.failure
        self.assertEqual(self.read(),(False,True))

    def test_stopped_animation_does_not_confirm_success(self):
        self.write(self.player['address']+748,struct.pack('<I',0))
        self.assertEqual(self.read(),(False,False))

    def test_changed_playback_getter_stays_blocked(self):
        self.write(0x90000,bytes(7))
        with self.assertRaises(ReflectionError):self.read()

    def test_ineligible_sequence_player_does_not_confirm_playback(self):
        self.write(self.player['address']+813,b'\1')
        self.assertEqual(self.read(),(False,False))
