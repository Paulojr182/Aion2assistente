import struct,unittest
from aion.native_player import ObjectRegistry,PlayerObservationError
from test_native_player import PlayerMemory


class WidgetMetaclassTests(unittest.TestCase):
    def setUp(self):
        self.memory=PlayerMemory();m=self.memory
        self.blueprint=0x70000;self.widget=0x71000;self.concrete=0x72000;self.instance=0x73000
        class_=m.classes[-1];cursor=struct.unpack('<II',m.read(m.pool+8,8))[1]
        for index,(address,name,size,meta,parent) in enumerate(((self.blueprint,'BlueprintGeneratedClass',512,class_,class_),
                (self.widget,'WidgetBlueprintGeneratedClass',520,class_,self.blueprint),
                (self.concrete,'HUD_TargetInfo_C',640,self.widget,0),(self.instance,'TargetInfo',0,self.concrete,0)),12):
            ident=cursor//2;encoded=name.encode();m.pack(m.block+cursor,'<H',len(encoded)<<6);m.write(m.block+cursor+2,encoded)
            cursor=(cursor+2+len(encoded)+1)&~1
            m.pack(m.items+index*24,'<Q',address);m.pack(m.items+index*24+16,'<I',100+index)
            m.pack(address+12,'<i',index);m.pack(address+16,'<Q',meta);m.pack(address+24,'<II',ident,0)
            m.pack(address+64,'<Q',parent);m.pack(address+88,'<i',size)
        m.pack(m.pool+8,'<II',0,cursor);m.pack(m.registry+36,'<i',16)
        m.pack(m.classes[3]+16,'<Q',self.blueprint)

    def test_widget_metaclass_requires_player_anchor(self):
        registry=ObjectRegistry(self.memory,self.memory.roots)
        with self.assertRaises(PlayerObservationError):registry.object(self.instance)

    def test_exact_current_player_metaclass_chain_accepted(self):
        registry=ObjectRegistry(self.memory,self.memory.roots);registry.allow_widgets(self.memory.classes[3])
        self.assertEqual(registry.object(self.instance)['class_name'],'HUD_TargetInfo_C');registry.verify()

    def test_wrong_widget_metaclass_parent_rejected(self):
        self.memory.pack(self.widget+64,'<Q',self.memory.classes[-1])
        registry=ObjectRegistry(self.memory,self.memory.roots);registry.allow_widgets(self.memory.classes[3])
        with self.assertRaises(PlayerObservationError):registry.object(self.instance)

    def test_invalid_widget_metaclass_registry_flags_rejected(self):
        self.memory.pack(self.memory.items+13*24+8,'<I',0x10000000)
        registry=ObjectRegistry(self.memory,self.memory.roots);registry.allow_widgets(self.memory.classes[3])
        with self.assertRaises(PlayerObservationError):registry.object(self.instance)
