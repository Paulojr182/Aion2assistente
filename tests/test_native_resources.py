import struct,unittest
from types import SimpleNamespace
from unittest.mock import patch
from aion.native_resources import actor_resources
from aion.native_player import PlayerObservationError
from aion.resource_layout import ResourceLayoutError
from aion.resource_container import ResourceContainerError


class NativeResourcesTests(unittest.TestCase):
    def setUp(self):
        self.actor={'address':0x100000,'index':7,'serial':13}
        self.layout={'private_offset':10040,'container_offset':176,'read_layout_validated':True}
        self.registry=SimpleNamespace(ancestry=lambda actor:[{'name':'AionCharacter','size':14528}],
            process=SimpleNamespace(read=lambda address,size:struct.pack('<Q',0x200000)),
            resolve_pair=lambda index,serial:dict(self.actor))

    def test_validated_actor_resources_exact(self):
        with patch('aion.native_resources.capture_resources',return_value={1:100,9:200,2:7,10:20}) as capture:
            result=actor_resources(self.registry,self.actor,self.layout)
        self.assertTrue(result['resources_observed']);self.assertEqual(result['health']['current_decimal'],'100')
        self.assertEqual(capture.call_args.args[1],0x200000+176)

    def test_actor_identity_change_rejected(self):
        self.registry.resolve_pair=lambda index,serial:None
        with patch('aion.native_resources.capture_resources',return_value={1:100,9:200}):
            with self.assertRaises(PlayerObservationError):actor_resources(self.registry,self.actor,self.layout)

    def test_private_pointer_change_rejected(self):
        reads=iter((0x200000,0x300000));self.registry.process.read=lambda address,size:struct.pack('<Q',next(reads))
        with patch('aion.native_resources.capture_resources',return_value={1:100,9:200}):
            with self.assertRaises(ResourceContainerError):actor_resources(self.registry,self.actor,self.layout)

    def test_unvalidated_layout_rejected_before_memory_read(self):
        self.layout['read_layout_validated']=False
        self.registry.process.read=lambda *args:self.fail('Must not read an unvalidated layout')
        with self.assertRaises(ResourceLayoutError):actor_resources(self.registry,self.actor,self.layout)

    def test_private_offset_beyond_owner_rejected(self):
        self.layout['private_offset']=14528
        with self.assertRaises(ResourceLayoutError):actor_resources(self.registry,self.actor,self.layout)

    def test_missing_mana_does_not_invent_mana(self):
        with patch('aion.native_resources.capture_resources',return_value={1:100,9:200}):
            result=actor_resources(self.registry,self.actor,self.layout)
        self.assertNotIn('mana',result);self.assertIn('mana_unavailable_reason',result)
