import struct
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from aion.native_flight import discover


class NativeFlightDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.memory={};self.registry=Mock()
        pawn={'address':0x10000,'index':1,'serial':2,'class_address':0x20000}
        function={'address':0x30000,'index':3,'serial':0,'class_name':'Function','class_size':224}
        self.registry.count=1
        self.registry.object.side_effect=lambda address:pawn if address==0x10000 else function
        self.registry.class_info.return_value={'name':'Pawn','parent':0}
        self.registry.slot.return_value=(0x30000,0)
        self.registry.names.resolve.return_value='StartFlying'
        header=bytearray(40);struct.pack_into('<IIQ',header,24,42,0,0x20000)
        self.memory[(0x30000,40)]=bytes(header)
        self.memory[(0x30000+216,8)]=struct.pack('<Q',0x40000)
        self.memory[(0x40000,512)]=b'\xc3'+bytes(511)
        self.process=SimpleNamespace(session='s',base=0x10000,image_size=0x100000,
                                     read=lambda address,size:self.memory[(address,size)])
        self.player={'player_present':True,'roles':{'player':pawn}}

    def run_discovery(self):
        with patch('aion.native_flight.ObjectRegistry',return_value=self.registry), \
             patch('aion.native_flight.observe_player',return_value=self.player):
            return discover(self.process,{})

    def test_registered_function_is_read_and_never_executed(self):
        report=self.run_discovery()
        self.assertEqual(report['functions'][0]['name'],'StartFlying')
        self.assertFalse(report['flight_transition_verified'])
        self.assertFalse(report['approved_in_game'])
        self.registry.verify.assert_called_once()

    def test_changed_entry_is_not_published(self):
        calls=0
        def read(address,size):
            nonlocal calls
            if address==0x40000:
                calls+=1
                if calls>1:return bytes(size)
            return self.memory[(address,size)]
        self.process.read=read
        with self.assertRaises(ValueError):self.run_discovery()

    def test_function_owner_outside_pawn_hierarchy_is_ignored(self):
        raw=bytearray(self.memory[(0x30000,40)]);struct.pack_into('<Q',raw,32,0x99999)
        self.memory[(0x30000,40)]=bytes(raw)
        self.assertEqual(self.run_discovery()['functions'],[])
