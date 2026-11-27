import struct
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from aion.native_inventory import observe_inventory
from aion.inventory_records import InventoryReadError, ITEM_DOMAINS
from aion.metadata_templates import MetadataRecoveryError


class NativeInventoryTests(unittest.TestCase):
    def setUp(self):
        self.memory = bytearray(0x50000)
        self.session = {'address': 0x10000, 'index': 10, 'serial': 20,
                        'class_name': 'AionCharSession', 'class_size': 38392}
        self.system = {'address': 0x30000, 'class_name': 'ItemSystem', 'class_size': 1560}
        struct.pack_into('<Q', self.memory, self.system['address']+32, self.session['address'])
        self.process = SimpleNamespace(base=0, session='p:1', read=self.read)
        self.anchors = tuple(('steam_host.retail_inventory_profile:'+hex(rva), 0x40000+i*8, b'CODE')
            for i, rva in enumerate((145335744,147706768,147816432,149607744,149607936,149608480,149608672)))
        for _, address, raw in self.anchors:self.memory[address:address+len(raw)] = raw
        self.player = {'player_present': True, 'roles': {'session': self.session,
                       'player': {'index': 30, 'serial': 40}}}
        self.registry = Mock()
        self.registry.object.return_value = self.session
        self.schema = Mock(read=self.read)
        self.schema.linked.return_value = self.system

    def read(self, address, size):return bytes(self.memory[address:address+size])

    def observe(self):
        with patch('aion.native_inventory.observe_player',return_value=self.player), \
             patch('aion.native_inventory.ObjectRegistry',return_value=self.registry), \
             patch('aion.native_inventory.ReflectionSchema',return_value=self.schema):
            return observe_inventory(self.process, {}, self.anchors)

    def test_empty_domains_keep_capacity_and_storage_roles_unknown(self):
        result = self.observe()
        self.assertEqual(result['stage'], 'item_domains_observed')
        self.assertEqual(result['player_identity'], (30, 40))
        self.assertFalse(result['inventory_capacity_observed'])
        self.assertFalse(result['storage_roles_classified'])
        self.assertFalse(result['atomic_snapshot'])
        self.assertFalse(result['game_actions_executed'])
        self.schema.verify.assert_called_once()
        self.registry.verify.assert_called_once()

    def test_other_character_owner_is_rejected(self):
        struct.pack_into('<Q', self.memory, self.system['address']+32, 0x20000)
        with self.assertRaises(InventoryReadError):self.observe()

    def test_extent_change_is_rejected(self):
        self.session['class_size'] += 8
        with self.assertRaises(InventoryReadError):self.observe()

    def test_code_change_during_observation_is_rejected(self):
        def verify():self.memory[self.anchors[0][1]] = 0
        self.schema.verify.side_effect = verify
        with self.assertRaises(MetadataRecoveryError):self.observe()

    def test_incomplete_profile_is_rejected(self):
        self.anchors = self.anchors[:-1]
        with self.assertRaises(InventoryReadError):self.observe()

    def test_quantity_change_after_other_domains_invalidates_whole_read(self):
        from aion.inventory_records import InventoryRecord
        def domain(read,quantity,root,mask,**kwargs):
            if mask!=1:return ()
            kwargs['quantity_journal'].append((0x45000,struct.pack('<q',5)))
            return (InventoryRecord(1,0,123,456,5),)
        struct.pack_into('<q',self.memory,0x45000,6)
        with patch('aion.native_inventory.read_item_domain',side_effect=domain):
            with self.assertRaises(InventoryReadError):self.observe()

    def test_absent_player_and_system_have_explicit_states(self):
        self.player['player_present'] = False
        self.assertFalse(self.observe()['player_present'])
        self.player['player_present'] = True
        self.schema.linked.return_value = None
        self.assertEqual(self.observe()['stage'], 'item_system_absent')
