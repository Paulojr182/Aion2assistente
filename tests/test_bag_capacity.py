import struct
import unittest
from aion.bag_capacity import bag_capacity,read_bag_capacity,accessor_root
from aion.inventory_records import InventoryReadError


class BagFormulaTests(unittest.TestCase):
    def test_bonus_counts_expansion_units_before_multiplication(self):
        result=bag_capacity(5,2,1,8,10)
        self.assertEqual(result['capacity'],64)
        self.assertEqual(result['maximum'],80)

    def test_capacity_is_clamped_before_multiplication(self):
        self.assertEqual(bag_capacity(5,4,3,8,10)['capacity'],80)

    def test_signed_native_sum_overflow_is_rejected_before_clamping(self):
        with self.assertRaises(InventoryReadError):bag_capacity(0x7fffffff,1,0,8,10)

    def test_invalid_native_counter_ranges_are_rejected(self):
        for values in ((5,200,100,8,10),(5,2,1,0,10),(5,2,1,101,10),
                       (5,2,1,8,0),(5,2,1,8,256),(True,2,1,8,10)):
            with self.subTest(values=values), self.assertRaises(InventoryReadError):bag_capacity(*values)

    def test_accessor_root_requires_expected_lea_instruction(self):
        code=bytearray(96);code[89:92]=b'\x48\x8d\x1d'
        struct.pack_into('<i',code,92,0x3000-0x1000-96)
        self.assertEqual(accessor_root(0x1000,bytes(code),0x10000),0x3000)
        code[89]=0
        with self.assertRaises(InventoryReadError):accessor_root(0x1000,bytes(code),0x10000)


class BagReaderTests(unittest.TestCase):
    def setUp(self):
        self.memory={}
        self.session=0x10000;self.config=0x20000;self.table=0x30000
        self.storage=0x40000;self.record=0x50000;self.control=0x60000
        self.write(self.session+1872,'<BB',2,1)
        self.write(self.config+528,'<II',5,8)
        self.write(self.table+96,'<Qii',self.storage,1,1)
        self.write(self.storage,'<QQ',self.record,self.control)
        self.write(self.control+8,'<i',1)
        self.write(self.record+16,'<H',10)

    def write(self,address,fmt,*values):
        self.memory.update((address+i,value) for i,value in enumerate(struct.pack(fmt,*values)))
    def read(self,address,size):return bytes(self.memory[address+i] for i in range(size))
    def parse(self):return read_bag_capacity(self.read,self.session,self.config,self.table)

    def test_reads_capacity_without_touching_purchase_prices(self):self.assertEqual(self.parse()['capacity'],64)

    def test_multiple_expansion_rows_are_ambiguous(self):
        self.write(self.table+96,'<Qii',self.storage,2,2)
        with self.assertRaises(InventoryReadError):self.parse()

    def test_expired_shared_reference_is_rejected(self):
        self.write(self.control+8,'<i',0)
        with self.assertRaises(InventoryReadError):self.parse()

    def test_mutable_counter_change_is_not_published(self):
        calls=0
        def read(address,size):
            nonlocal calls
            if address==self.session+1872:
                calls+=1
                if calls>1:return b'\x03\x01'
            return self.read(address,size)
        with self.assertRaises(InventoryReadError):
            read_bag_capacity(read,self.session,self.config,self.table)
