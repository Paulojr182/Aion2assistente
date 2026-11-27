from pathlib import Path
import json,struct,unittest
from aion.scene_objects import ObjectKey,decode_key,read_collection,SceneReadError


class SceneMemory:
    def __init__(self,count=2,external=True):
        self.memory=bytearray(8192);self.header=0x10000;self.storage=0x11000;self.buckets=0x10100
        self.pack(self.header,'<Q',self.storage);self.pack(self.header+72,'<I',count)
        self.pack(self.header+64,'<Q',self.buckets if external else 0)
        self.bucket_address=self.buckets if external else self.header+56
        for i in range(count):self.pack(self.bucket_address+4*i,'<i',-1)
        self.size=0
    def pack(self,address,fmt,*args):struct.pack_into(fmt,self.memory,address-self.header,*args)
    def read(self,address,size):
        offset=address-self.header
        if offset<0 or offset+size>len(self.memory):raise OSError('Outside fixture')
        return bytes(self.memory[offset:offset+size])
    def add(self,key):
        index=self.size;self.size+=1;address=self.storage+40*index
        count=struct.unpack_from('<I',self.memory,72)[0];bucket=key.hash_u32()&(count-1)
        old=struct.unpack('<i',self.read(self.bucket_address+4*bucket,4))[0]
        self.pack(address,'<B',key.tag);self.pack(address+8,'<Q',key.payload);self.pack(address+16,'<B',key.extra)
        self.pack(address+24,'<iI',100+index,200+index);self.pack(address+32,'<i',old)
        self.pack(self.bucket_address+4*bucket,'<i',index)
        self.pack(self.header+8,'<I',self.size)
        return address


class HashTests(unittest.TestCase):
    def test_extracted_native_arithmetic_vectors(self):
        data=json.loads((Path(__file__).parent/'scene_hash_vectors.json').read_text())
        for v in data:
            with self.subTest(v=v):
                self.assertEqual(ObjectKey(v['tag'],int(v['payload']),v['extra']).hash_u32(),v['hash'])

    def test_padding_is_not_semantic_identity(self):
        first=bytearray(24);first[0]=2;struct.pack_into('<Q',first,8,123)
        second=bytearray(first);second[3]=255
        self.assertEqual(decode_key(bytes(first)),decode_key(bytes(second)))

    def test_invalid_tag_or_empty_payload(self):
        for raw in (bytes(24),b'\3'+bytes(23)):
            with self.assertRaises(SceneReadError):decode_key(raw)


class CollectionTests(unittest.TestCase):
    def setUp(self):self.fixture=SceneMemory()
    def parse(self,**kwargs):return read_collection(self.fixture.read,self.fixture.header,**kwargs)
    def test_two_reachable_nodes(self):
        self.fixture.add(ObjectKey(1,10,0));self.fixture.add(ObjectKey(2,2**48+2,7))
        result=self.parse();self.assertEqual(len(result.nodes),2)
        self.assertEqual({n.weak_serial for n in result.nodes},{200,201})
    def test_target_scan_keeps_known_node_behind_unknown_key(self):
        self.fixture=SceneMemory(count=1,external=False)
        known=ObjectKey(1,9,0)
        self.fixture.add(known)
        unknown=self.fixture.add(ObjectKey(3,10,0))
        with self.assertRaises(SceneReadError):
            self.parse()
        result=self.parse(known_keys_only=True)
        self.assertEqual([node.key for node in result.nodes],[known])
        self.assertEqual(result.skipped_keys,1)
        self.fixture.pack(unknown+32,'<i',1)
        with self.assertRaises(SceneReadError):
            self.parse(known_keys_only=True)

    def test_empty_collection_does_not_dereference_node_storage(self):
        self.fixture.pack(self.fixture.header,'<Q',0)
        self.assertEqual(self.parse().nodes,())
    def test_inline_bucket(self):
        self.fixture=SceneMemory(count=1,external=False);self.fixture.add(ObjectKey(1,9,0))
        self.assertEqual(len(self.parse().nodes),1)
    def test_cycle_rejected(self):
        address=self.fixture.add(ObjectKey(1,3,0));self.fixture.pack(address+32,'<i',0)
        with self.assertRaises(SceneReadError):self.parse()
    def test_duplicate_semantic_key_rejected(self):
        self.fixture.add(ObjectKey(1,3,0));self.fixture.add(ObjectKey(1,3,0))
        with self.assertRaises(SceneReadError):self.parse()
    def test_wrong_bucket_rejected(self):
        key=ObjectKey(1,3,0);self.fixture.add(key);bucket=key.hash_u32()&1
        self.fixture.pack(self.fixture.bucket_address+4*bucket,'<i',-1)
        self.fixture.pack(self.fixture.bucket_address+4*(1-bucket),'<i',0)
        with self.assertRaises(SceneReadError):self.parse()
    def test_huge_bucket_count_rejected(self):
        self.fixture.add(ObjectKey(1,3,0));self.fixture.pack(self.fixture.header+72,'<I',0x80000000)
        with self.assertRaises(SceneReadError):self.parse()
    def test_node_index_out_of_bounds_rejected(self):
        self.fixture.add(ObjectKey(1,3,0));self.fixture.pack(self.fixture.bucket_address,'<i',65536)
        with self.assertRaises(SceneReadError):self.parse()
    def test_node_limit(self):
        self.fixture.add(ObjectKey(1,1,0));self.fixture.add(ObjectKey(1,2,0))
        with self.assertRaises(SceneReadError):self.parse(max_nodes=1)
    def test_verification_counts_toward_byte_budget(self):
        with self.assertRaises(SceneReadError):self.parse(max_bytes=76)
    def test_mutation_after_read_rejected(self):
        self.fixture.add(ObjectKey(1,3,0));result=self.parse()
        self.fixture.pack(self.fixture.header+8,'<I',2)
        with self.assertRaises(SceneReadError):result.verify(self.fixture.read)
