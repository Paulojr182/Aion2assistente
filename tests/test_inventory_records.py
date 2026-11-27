import struct
import unittest
from dataclasses import replace
from aion.inventory_records import InventoryReadError, aggregate_items, read_item_domain


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.memory = bytearray(0x10000)
        self.root, self.storage, self.record = 0x10000, 0x11000, 0x12000
        self.write(self.root, '<Qii', self.storage, 3, 3)
        self.write(self.root+16, '<I', 0b101)
        self.write(self.root+32, '<Qii', 0, 3, 32)
        self.write(self.root+52, '<i', 1)
        self.write(self.root+56, '<i', 0)
        self.write(self.root+64, '<Qi', 0, 1)
        for slot, instance, definition, count, following in ((0, 1, 123, 5, 2), (2, 2, 123, 7, -1)):
            record = self.record+slot*64
            self.write(self.storage+slot*32, '<QQQi', instance, record, 0, following)
            self.write(record, '<QI', instance, definition)
            self.write(record+16, '<q', count)

    def write(self, address, fmt, *values):
        raw = struct.pack(fmt, *values)
        self.memory[address-0x10000:address-0x10000+len(raw)] = raw

    def read(self, address, size):
        return bytes(self.memory[address-0x10000:address-0x10000+size])

    def parse(self, **kwargs):
        return read_item_domain(self.read, self.read, self.root, 1, **kwargs)

    def test_sparse_slots_and_stack_aggregation(self):
        records = self.parse()
        self.assertEqual([r.slot for r in records], [0, 2])
        self.assertEqual(aggregate_items(records), ((123, 12),))

    def test_empty_domain(self):
        self.memory[:80] = bytes(80)
        self.assertEqual(self.parse(), ())

    def test_cycle_rejected(self):
        self.write(self.storage+2*32+24, '<i', 0)
        with self.assertRaises(InventoryReadError):self.parse()

    def test_free_slot_cannot_appear_in_hash(self):
        self.write(self.storage+24, '<i', 1)
        with self.assertRaises(InventoryReadError):self.parse()

    def test_bitmap_must_reconcile_active_count(self):
        self.write(self.root+16, '<I', 1)
        with self.assertRaises(InventoryReadError):self.parse()

    def test_identity_must_match_node(self):
        self.write(self.record, '<Q', 99)
        with self.assertRaises(InventoryReadError):self.parse()

    def test_negative_quantity_rejected(self):
        self.write(self.record+16, '<q', -1)
        with self.assertRaises(InventoryReadError):self.parse()

    def test_quantity_change_requires_new_observation(self):
        counts = {}
        def quantity(address, size):
            counts[address] = counts.get(address, 0)+1
            return self.read(address, size) if counts[address] == 1 else struct.pack('<q', 999)
        with self.assertRaises(InventoryReadError):
            read_item_domain(self.read, quantity, self.root, 1)

    def test_structure_changed_during_publication(self):
        calls = 0
        def read(address, size):
            nonlocal calls
            if address == self.root:
                calls += 1
                if calls > 1:return bytes(size)
            return self.read(address, size)
        with self.assertRaises(InventoryReadError):
            read_item_domain(read, self.read, self.root, 1)

    def test_budget_and_domain_validation(self):
        with self.assertRaises(InventoryReadError):self.parse(max_bytes=160)
        for domain in (0, 3, True):
            with self.subTest(domain=domain), self.assertRaises(InventoryReadError):
                read_item_domain(self.read, self.read, self.root, domain)

    def test_duplicate_instances_cannot_be_aggregated_twice(self):
        records = self.parse()
        with self.assertRaises(InventoryReadError):aggregate_items((records[0], records[0]))
        with self.assertRaises(InventoryReadError):aggregate_items((replace(records[0], quantity=-1),))


if __name__ == '__main__':unittest.main()
