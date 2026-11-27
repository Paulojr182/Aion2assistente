import struct,unittest
from aion.name_pool import NamePoolReader,NamePoolError,valid_registry_limits
from aion.name_pool import verify_name_prefix


class NamePoolTests(unittest.TestCase):
    def setUp(self):
        self.memory=bytearray(1024)
        struct.pack_into('<II',self.memory,8,0,16)
        struct.pack_into('<Q',self.memory,16,0x10200)
        struct.pack_into('<H',self.memory,512,4<<6)
        self.memory[514:518]=b'None'
        self.read=lambda address,size:bytes(self.memory[address-0x10000:address-0x10000+size])
        self.reader=NamePoolReader(self.read,0x10000)

    def test_none_sentinel(self):self.assertEqual(self.reader.resolve(0),'None')

    def test_unallocated_block(self):
        with self.assertRaises(NamePoolError):self.reader.resolve(65536)

    def test_name_beyond_allocated_cursor(self):
        struct.pack_into('<I',self.memory,12,4)
        with self.assertRaises(NamePoolError):self.reader.resolve(0)

    def test_partial_reads_rejected(self):
        reader=NamePoolReader(lambda address,size:b'',0x10000)
        with self.assertRaises(NamePoolError):reader.resolve(0)

    def test_budget_bounded(self):
        reader=NamePoolReader(self.read,0x10000,budget=8)
        with self.assertRaises(NamePoolError):reader.resolve(0)

    def test_utf16_wide(self):
        struct.pack_into('<H',self.memory,512,(2<<6)|1)
        self.memory[514:518]='Áç'.encode('utf-16-le')
        self.assertEqual(self.reader.resolve(0),'Áç')


class RegistryLimitTests(unittest.TestCase):
    def test_observed_capacity_is_not_live_count(self):
        self.assertTrue(valid_registry_limits(2162688,396723,33,7))

    def test_live_count_limit_remains_bounded(self):
        self.assertFalse(valid_registry_limits(2162688,2000001,33,33))

    def test_count_cannot_exceed_allocated_chunks(self):
        self.assertFalse(valid_registry_limits(2162688,396723,33,6))

    def test_capacity_must_match_chunk_capacity(self):
        self.assertFalse(valid_registry_limits(2162687,396723,33,7))

    def test_allocated_chunks_cannot_exceed_capacity(self):
        self.assertFalse(valid_registry_limits(2162688,396723,33,34))


class PrefixTests(unittest.TestCase):
    def setUp(self):
        self.fixture=NamePoolTests();self.fixture.setUp()
        cursor=0
        for name in ('None','ByteProperty','IntProperty','BoolProperty','FloatProperty'):
            data=name.encode();struct.pack_into('<H',self.fixture.memory,512+cursor,len(data)<<6)
            self.fixture.memory[514+cursor:514+cursor+len(data)]=data
            cursor=(cursor+2+len(data)+1)&~1
        struct.pack_into('<I',self.fixture.memory,12,cursor)

    def test_original_five_name_prefix(self):
        reader=NamePoolReader(self.fixture.read,0x10000)
        self.assertEqual(verify_name_prefix(reader),5)

    def test_similar_pool_with_wrong_prefix_is_rejected(self):
        self.fixture.memory[520]=ord('X')
        with self.assertRaises(NamePoolError):verify_name_prefix(NamePoolReader(self.fixture.read,0x10000))
