import struct,unittest
from aion.native_player import observe_player,PlayerObservationError


class PlayerMemory:
    def __init__(self):
        self.base=0x10000;self.memory=bytearray(0x90000)
        self.roots={'name_pool_rva':0x1000,'registry_rva':0x2000,'global_weak_rva':0x3000}
        self.pool=0x11000;self.registry=0x12000;self.block=0x20000
        self.chunks=0x18000;self.items=0x22000
        self.objects=[0x40000,0x42000,0x44000,0x48000]
        definitions=[('AionGameInstance',2048),('AionCharSession',512),('AionObjectManager',4096),
                     ('BPCh_PcBase_C',14416),('AionCharacter',14416),('Actor',832),('Object',40),('Class',256)]
        self.classes=[0x60000+0x1000*i for i in range(len(definitions))]
        cursor=0;ids={}
        for name in ['None']+[name for name,_ in definitions]:
            ids[name]=cursor//2;encoded=name.encode()
            self.pack(self.block+cursor,'<H',len(encoded)<<6)
            self.write(self.block+cursor+2,encoded)
            cursor=(cursor+2+len(encoded)+1)&~1
        self.pack(self.pool+8,'<II',0,cursor);self.pack(self.pool+16,'<Q',self.block)
        count=len(self.objects)+len(self.classes)
        self.pack(self.registry+16,'<Q',self.chunks);self.pack(self.chunks,'<Q',self.items)
        self.pack(self.registry+32,'<iiii',65536,count,1,1)
        for i,address in enumerate(self.objects+self.classes):
            self.pack(self.items+24*i,'<Q',address);self.pack(self.items+24*i+16,'<I',100+i)
            self.pack(address+12,'<i',i)
        for i,(name,size) in enumerate(definitions):
            address=self.classes[i]
            self.pack(address+16,'<Q',self.classes[-1]);self.pack(address+24,'<I',ids[name])
            self.pack(address+88,'<i',size)
        for i,address in enumerate(self.objects):self.pack(address+16,'<Q',self.classes[i])
        self.pack(self.classes[3]+64,'<Q',self.classes[4])
        self.pack(self.classes[4]+64,'<Q',self.classes[5])
        self.pack(self.classes[5]+64,'<Q',self.classes[6])
        self.pack(self.base+self.roots['global_weak_rva'],'<iI',0,100)
        self.pack(self.objects[0]+1072,'<Q',self.objects[1])
        self.pack(self.objects[1]+56,'<Q',self.objects[2])
        self.pack(self.objects[2]+72,'<iI',3,103)

    def write(self,address,value):
        offset=address-self.base;self.memory[offset:offset+len(value)]=value
    def pack(self,address,fmt,*values):self.write(address,struct.pack(fmt,*values))
    def read(self,address,size):
        offset=address-self.base
        if offset<0 or offset+size>len(self.memory):raise OSError('Invalid test address')
        return bytes(self.memory[offset:offset+size])


class PlayerChainTests(unittest.TestCase):
    def setUp(self):self.memory=PlayerMemory()
    def test_complete_original_chain(self):
        result=observe_player(self.memory,self.memory.roots)
        self.assertTrue(result['player_present'])
        self.assertEqual(result['roles']['player']['class_name'],'BPCh_PcBase_C')
        self.assertFalse(result['gameplay_validated'])
        self.assertFalse(result['game_actions_executed'])
    def test_expired_weak_reference_rejected(self):
        self.memory.pack(self.memory.objects[2]+72,'<iI',3,999)
        with self.assertRaises(PlayerObservationError):observe_player(self.memory,self.memory.roots)
    def test_wrong_pointer_class_rejected(self):
        self.memory.pack(self.memory.objects[0]+1072,'<Q',self.memory.objects[2])
        with self.assertRaises(PlayerObservationError):observe_player(self.memory,self.memory.roots)
    def test_missing_player_is_not_reported_as_present(self):
        self.memory.pack(self.memory.objects[2]+72,'<iI',-1,0)
        result=observe_player(self.memory,self.memory.roots)
        self.assertFalse(result['player_present'])
    def test_recycled_object_index_rejected(self):
        self.memory.pack(self.memory.objects[3]+12,'<i',2)
        with self.assertRaises(PlayerObservationError):observe_player(self.memory,self.memory.roots)

    def test_native_classes_do_not_require_allocated_weak_serial(self):
        for index in range(4,4+len(self.memory.classes)):
            self.memory.pack(self.memory.items+24*index+16,'<I',0)
        self.assertTrue(observe_player(self.memory,self.memory.roots)['player_present'])

    def test_strong_links_without_weak_serial_remain_registry_checked(self):
        for index in (1,2):self.memory.pack(self.memory.items+24*index+16,'<I',0)
        self.assertTrue(observe_player(self.memory,self.memory.roots)['player_present'])

    def test_weak_target_still_requires_matching_nonzero_serial(self):
        self.memory.pack(self.memory.items+16,'<I',0)
        with self.assertRaises(PlayerObservationError):observe_player(self.memory,self.memory.roots)

    def test_unreachable_flags_still_reject_strong_links(self):
        self.memory.pack(self.memory.items+24+8,'<I',0x10000000)
        with self.assertRaises(PlayerObservationError):observe_player(self.memory,self.memory.roots)
