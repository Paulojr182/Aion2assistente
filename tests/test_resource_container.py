import struct,unittest
from aion.resource_container import capture_resources,ResourceContainerError
from aion.resource_values import decode_health,decode_mana,ResourceValueError


class ResourceTests(unittest.TestCase):
    def fixture(self):
        self.base=0x100000;self.data=0x200000
        self.header=bytearray(84);self.entries=bytearray(96)
        struct.pack_into('<Qii',self.header,8,self.data,4,4)
        struct.pack_into('<I',self.header,24,15)
        struct.pack_into('<i',self.header,48,4)
        struct.pack_into('<ii',self.header,56,-1,0)
        struct.pack_into('<i',self.header,64,0)
        struct.pack_into('<i',self.header,80,1)
        for slot,(key,value) in enumerate(((1,19654),(9,19654),(2,4155),(10,4155))):
            self.entries[slot*24]=key
            struct.pack_into('<Qii',self.entries,slot*24+8,value,slot+1 if slot<3 else -1,0)
        def read(address,size):
            for start,raw in ((self.base,self.header),(self.data,self.entries)):
                if start<=address and address+size<=start+len(raw):return bytes(raw[address-start:address-start+size])
            raise AssertionError('Unexpected read')
        return read

    def test_health_and_mana_from_chained_map(self):
        values=capture_resources(self.fixture(),self.base)
        self.assertEqual(decode_health(values).current,19654)
        self.assertEqual(decode_mana(values).maximum,4155)

    def test_cycle_rejected(self):
        read=self.fixture();struct.pack_into('<i',self.entries,88,0)
        with self.assertRaises(ResourceContainerError):capture_resources(read,self.base)

    def test_duplicate_key_rejected(self):
        read=self.fixture();self.entries[24]=1
        with self.assertRaises(ResourceContainerError):capture_resources(read,self.base)

    def test_free_slot_in_chain_rejected(self):
        read=self.fixture();struct.pack_into('<I',self.header,24,13);struct.pack_into('<ii',self.header,56,1,1)
        with self.assertRaises(ResourceContainerError):capture_resources(read,self.base)

    def test_unreachable_occupied_slot_rejected(self):
        read=self.fixture();struct.pack_into('<i',self.entries,16,-1)
        with self.assertRaises(ResourceContainerError):capture_resources(read,self.base)

    def test_external_storage_overlap_rejected(self):
        read=self.fixture();struct.pack_into('<Q',self.header,8,self.base)
        with self.assertRaises(ResourceContainerError):capture_resources(read,self.base)

    def test_budget_rejected_before_storage_read(self):
        read=self.fixture();calls=[]
        def bounded(address,size):calls.append((address,size));return read(address,size)
        with self.assertRaises(ResourceContainerError):capture_resources(bounded,self.base,max_bytes=168)
        self.assertEqual(calls,[(self.base,84)])

    def test_concurrent_value_change_rejected(self):
        read=self.fixture();calls=0
        def changing(address,size):
            nonlocal calls
            raw=read(address,size)
            if address==self.data:
                calls+=1
                if calls==2:return bytes([raw[0]^1])+raw[1:]
            return raw
        with self.assertRaises(ResourceContainerError):capture_resources(changing,self.base)

    def test_exact_large_health_preserved(self):
        pair=decode_health({1:(1<<60)+1,9:(1<<60)+2})
        self.assertEqual(pair.current,(1<<60)+1)
        self.assertEqual(pair.to_dict()['current_decimal'],str((1<<60)+1))

    def test_mana_uses_low_signed32(self):
        self.assertEqual(decode_mana({2:0xdeadbeef00000007,10:10}).current,7)
        with self.assertRaises(ResourceValueError):decode_mana({2:0x80000000,10:10})

    def test_missing_negative_and_noninteger_resources_rejected(self):
        for raw in ({1:2},{1:-1,9:3},{1:True,9:3},{1:1<<63,9:3},{1:1<<64,9:3}):
            with self.subTest(raw=raw),self.assertRaises(ResourceValueError):decode_health(raw)
