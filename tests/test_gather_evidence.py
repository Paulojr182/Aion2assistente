import copy
from dataclasses import replace
import unittest
from aion.gather_evidence import GatherSourceHistory,build_gather_evidence,inventory_totals
from aion.gather_receipt import GatherReceipt,GatherOutcome
from aion.macro_loop import MacroSnapshot
from aion.native_gather_progress import GatherProgressFrame


class NativeEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.identity={'session':'process:1','player_present':True,'player_identity':(1,2),
                       'character_session_identity':(3,4)}
        self.target={'identity':(10,20),'environment_key':'123','object_key':(2,123,9),
                     'source':{'id':1080001,'name':'Od_01'}}
        self.source={**self.identity,'targets':[self.target]}
        self.inventory={**self.identity,'read_consistency_verified':True,'inventory_capacity_observed':True,
            'primary_bag_domain_classified':True,'primary_bag_domain':1,'observed_domains':[1,2,4,8,128],
            'capacity':10,'used_slots':1,'free_slots':9,'items':[
                {'domain':1,'instance_id':100,'definition_id':123,'quantity':5}]}
        self.interactions={**self.identity,'layout_code_validated':True,'receipt_eligible':True,'actions':[]}
        self.snapshot=MacroSnapshot('character:1',1,100,100,False,None,player_identity=(1,2))
        self.progress=GatherProgressFrame('process:1','progress_hidden')
        self.history=GatherSourceHistory()
        self.sources=self.history.observe(self.snapshot.scope,[self.target])
        self.owned={'target':(2,123,9),'client_started':True,'client_ended':False,
                    'object_index':30,'serial_number':40,'layout_code_validated':True}

    def evidence(self,time=1):
        return build_gather_evidence(replace(self.snapshot,captured_at=time),'process:1',self.source,
            self.inventory,self.interactions,self.progress,self.sources)[0][0]

    def start(self,receipt):
        self.interactions['actions']=[self.owned]
        self.progress=GatherProgressFrame('process:1','progress_visible',1080001,False,False,False)
        self.assertEqual(receipt.observe(self.evidence(2)),GatherOutcome.WAITING)

    def test_owned_collection_is_confirmed_after_actor_disappears_and_inventory_grows(self):
        receipt=GatherReceipt(self.evidence())
        self.start(receipt)
        self.source['targets']=[]
        self.sources=self.history.observe(self.snapshot.scope,[])
        self.interactions['actions']=[]
        self.progress=GatherProgressFrame('process:1','progress_hidden')
        self.inventory['items'][0]['quantity']=6
        self.assertEqual(receipt.observe(self.evidence(3)),GatherOutcome.SUCCESS)

    def test_transfer_between_domains_is_not_an_item_gain(self):
        receipt=GatherReceipt(self.evidence())
        self.start(receipt)
        self.interactions['actions']=[]
        self.progress=GatherProgressFrame('process:1','progress_hidden')
        self.inventory['items'][0]['domain']=4
        self.inventory.update(used_slots=0,free_slots=10)
        self.assertEqual(receipt.observe(self.evidence(3)),GatherOutcome.WAITING)

    def test_native_failure_cannot_be_overridden_by_an_inventory_gain(self):
        receipt=GatherReceipt(self.evidence())
        self.start(receipt)
        self.inventory['items'][0]['quantity']=6
        self.progress=GatherProgressFrame('process:1','progress_visible',1080001,True,False,True)
        self.assertEqual(receipt.observe(self.evidence(3)),GatherOutcome.FAILURE)

    def test_replacement_interaction_same_resource_is_not_the_original_attempt(self):
        receipt=GatherReceipt(self.evidence())
        self.start(receipt)
        self.interactions['actions']=[{**self.owned,'serial_number':41}]
        self.assertEqual(receipt.observe(self.evidence(3)),GatherOutcome.OTHER_INTERACTION)

    def test_foreign_interaction_is_attributed_without_allowing_a_receipt(self):
        receipt=GatherReceipt(self.evidence())
        self.interactions['actions']=[{**self.owned,'target':(2,999,9)}]
        self.assertEqual(receipt.observe(self.evidence(2)),GatherOutcome.OTHER_INTERACTION)

    def test_wrong_session_unverified_interaction_or_wrong_progress_is_rejected(self):
        self.inventory['session']='other'
        with self.assertRaises(ValueError):self.evidence()
        self.inventory['session']='process:1'
        self.interactions['receipt_eligible']=False
        with self.assertRaises(ValueError):self.evidence()
        self.interactions['receipt_eligible']=True
        self.interactions['actions']=[self.owned]
        self.progress=GatherProgressFrame('process:1','progress_visible',1080002,False,False,False)
        with self.assertRaises(ValueError):self.evidence()

    def test_partial_or_inconsistent_inventory_is_rejected(self):
        for changes in ({'items_truncated':True},{'free_slots':10},{'primary_bag_domain_classified':False}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                inventory_totals({**self.inventory,**changes})

    def test_reused_key_retires_old_actor_generation(self):
        old=self.sources[0].identity
        replacement={**self.target,'identity':(11,21)}
        self.sources=self.history.observe(self.snapshot.scope,[replacement])
        self.assertNotIn(old,{source.identity for source in self.sources})
        self.assertEqual(self.history.observe('character:2',[]),())

    def test_duplicate_scene_key_cannot_silently_replace_one_candidate(self):
        with self.assertRaises(ValueError):
            self.history.observe(self.snapshot.scope,[self.target,{**self.target,'identity':(11,21)}])
