import struct,unittest
from aion.dialog_map import read_dialog_map,DialogMapError


class DialogMapTests(unittest.TestCase):
    def fixture(self):
        self.header=bytearray(80);self.entries=bytearray(64)
        struct.pack_into('<Qii',self.header,0,0x20000,2,2)
        struct.pack_into('<I',self.header,16,3)
        struct.pack_into('<iiii',self.header,40,2,128,-1,0)
        struct.pack_into('<i',self.header,56,0);struct.pack_into('<i',self.header,72,1)
        for index in range(2):
            struct.pack_into('<III',self.entries,index*32,index+1,0,0)
            struct.pack_into('<Qii',self.entries,index*32+16,0x30000+index*0x1000,index+1 if not index else -1,0)
        def read(address,size):return bytes((self.header if address==0x10000 else self.entries)[:size])
        return read

    def test_dialog_chains_and_pointers(self):
        result=read_dialog_map(self.fixture(),0x10000)
        self.assertEqual([address for _,address in result],[0x30000,0x31000])

    def test_cyclic_chain_rejected(self):
        read=self.fixture();struct.pack_into('<i',self.entries,56,0)
        with self.assertRaises(DialogMapError):read_dialog_map(read,0x10000)

    def test_unreachable_occupied_dialog_rejected(self):
        read=self.fixture();struct.pack_into('<i',self.entries,24,-1)
        with self.assertRaises(DialogMapError):read_dialog_map(read,0x10000)

    def test_bucket_mismatch_rejected(self):
        read=self.fixture();struct.pack_into('<i',self.entries,60,1)
        with self.assertRaises(DialogMapError):read_dialog_map(read,0x10000)

    def test_changed_storage_rejected(self):
        read=self.fixture();calls=0
        def changing(address,size):
            nonlocal calls
            raw=read(address,size)
            if address==0x20000:
                calls+=1
                if calls==2:return bytes([raw[0]^1])+raw[1:]
            return raw
        with self.assertRaises(DialogMapError):read_dialog_map(changing,0x10000)
