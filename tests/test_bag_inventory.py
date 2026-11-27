import copy
import unittest
from unittest.mock import patch
from aion.bag_inventory import merge_bag_inventory
from aion.bag_capacity import bag_capacity
from aion.inventory_records import InventoryReadError
from aion.native_inventory import observe_inventory_with_bag


class BagInventoryTests(unittest.TestCase):
    def setUp(self):
        identity={'session':'s:1','player_identity':(1,2),'character_session_identity':(3,4)}
        self.bag={**identity,**bag_capacity(3,0,0,1,10),'inventory_capacity_observed':True}
        self.inventory={**identity,'player_present':True,'read_consistency_verified':True,
            'observed_domains':[1,2,4,8,128],'items':[
                {'domain':1,'instance_id':1,'definition_id':123,'quantity':100},
                {'domain':1,'instance_id':2,'definition_id':456,'quantity':0},
                {'domain':4,'instance_id':3,'definition_id':789,'quantity':1}]}

    def merge(self):return merge_bag_inventory(self.inventory,self.bag,self.bag)

    def test_occupancy_counts_domain_one_records_including_allocated_empty_quantity(self):
        result=self.merge()
        self.assertEqual(result['used_slots'],2)
        self.assertEqual(result['free_slots'],1)
        self.assertTrue(result['primary_bag_domain_classified'])
        self.assertFalse(result['storage_roles_classified'])
        self.assertEqual(result['unclassified_domains'],[2,4,8,128])

    def test_cross_character_or_changed_capacity_is_rejected(self):
        for changes in ({'capacity':4},{'paid':1},{'character_session_identity':(9,9)}):
            with self.subTest(changes=changes),self.assertRaises(InventoryReadError):
                merge_bag_inventory(self.inventory,self.bag,{**self.bag,**changes})

    def test_inconsistent_capacity_cannot_be_claimed_by_two_equal_reports(self):
        self.bag['capacity']=999
        with self.assertRaises(InventoryReadError):self.merge()

    def test_more_occupied_records_than_capacity_is_rejected(self):
        self.bag.update(bag_capacity(1,0,0,1,10))
        with self.assertRaises(InventoryReadError):self.merge()

    def test_missing_domains_and_truncation_are_rejected(self):
        for changes in ({'observed_domains':[1]},{'items_truncated':True},
                        {'read_consistency_verified':False},{'items':None}):
            with self.subTest(changes=changes),self.assertRaises(InventoryReadError):
                merge_bag_inventory({**self.inventory,**changes},self.bag,self.bag)

    def test_duplicate_instance_is_not_counted_twice(self):
        self.inventory['items'].append(copy.deepcopy(self.inventory['items'][0]))
        with self.assertRaises(InventoryReadError):self.merge()

    def test_capacity_is_observed_before_and_after_inventory(self):
        with patch('aion.native_bag.observe_bag_state',side_effect=[self.bag,self.bag]) as bag, \
             patch('aion.native_inventory.observe_inventory',return_value=self.inventory):
            report=observe_inventory_with_bag(None,{},'.',(),())
        self.assertEqual(bag.call_count,2)
        self.assertEqual(report['free_slots'],1)
