import unittest
from test_native_player import PlayerMemory
from aion.native_scene import observe_scene
from aion.scene_objects import SceneReadError


class SceneObservationTests(unittest.TestCase):
    def setUp(self):
        self.memory=PlayerMemory();self.manager=self.memory.objects[2]
        self.header=self.manager+400;self.node=0x52000
        m=self.memory
        m.pack(self.header,'<Q',self.node);m.pack(self.header+8,'<I',1)
        m.pack(self.header+56,'<i',0);m.pack(self.header+72,'<I',1)
        m.pack(self.node,'<B',1);m.pack(self.node+8,'<Q',1234)
        m.pack(self.node+24,'<iI',3,103);m.pack(self.node+32,'<i',-1)

    def test_only_reachable_registered_objects_returned(self):
        result=observe_scene(self.memory,self.memory.roots)
        collection=result['collections'][0]
        self.assertEqual(collection['reachable_nodes'],1)
        self.assertEqual(collection['validated_objects'],1)
        self.assertEqual(collection['entries'][0]['class_name'],'BPCh_PcBase_C')
        self.assertFalse(result['combat_eligibility_validated'])
        self.assertFalse(result['game_actions_executed'])

    def test_expired_scene_weak_reference_not_marked_targetable(self):
        self.memory.pack(self.node+24,'<iI',3,999)
        result=observe_scene(self.memory,self.memory.roots)
        self.assertEqual(result['collections'][0]['entries'],[])
        self.assertEqual(result['collections'][0]['expired_or_unresolved'],1)

    def test_collection_must_fit_manager_class(self):
        self.memory.pack(self.memory.classes[2]+88,'<i',128)
        with self.assertRaises(SceneReadError):observe_scene(self.memory,self.memory.roots)

    def test_corrupt_scene_chain_rejected(self):
        self.memory.pack(self.node+32,'<i',0)
        with self.assertRaises(SceneReadError):observe_scene(self.memory,self.memory.roots)

    def test_diagnostic_limit_preserves_total_and_marks_truncation(self):
        result=observe_scene(self.memory,self.memory.roots,report_limit=0)
        self.assertEqual(result['collections'][0]['validated_objects'],1)
        self.assertEqual(result['collections'][0]['entries'],[])
        self.assertTrue(result['collections'][0]['report_truncated'])
