import struct
import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
from aion.interaction_widgets import matching_interaction_prompts,walk_available_widgets
from aion.reflection_fields import ReflectionError
from aion.target_code import widget_availability


class InteractionWidgetTests(unittest.TestCase):
    def setUp(self):
        self.memory={};self.objects={};self.links={};self.hidden=set()
        def object_(index,*classes):
            obj={'address':0x10000+index*0x1000,'index':index,'serial':100+index,
                 'class_size':2048,'class_name':classes[-1],'classes':classes}
            self.objects[obj['address']]=obj
            return obj
        self.root=object_(0,'Widget','PanelWidget')
        self.prompts=[object_(i,'Widget','UserWidget','AionWidget_HUD_InteractionActionKey') for i in (1,2)]
        self.buttons=[object_(i,'Widget','AionButton') for i in (3,4)]
        self.trees=[object_(i,'WidgetTree') for i in (5,6)]
        self.slots=[object_(i,'PanelSlot') for i in (7,8)]
        self.registry=Mock()
        self.registry.object.side_effect=lambda address:self.objects[address]
        self.registry.ancestry.side_effect=lambda obj:[{'name':name} for name in obj['classes']]
        self.schema=Mock()
        self.schema.linked.side_effect=lambda obj,owner,name:self.links.get((obj['address'],name))
        self.schema.field.side_effect=lambda obj,owner,name:SimpleNamespace(
            kind='ArrayProperty' if name=='Slots' else 'IntProperty',count=1,number=0,
            stride=16 if name=='Slots' else 4,offset=128 if name=='Slots' else 160)
        self.schema.read.side_effect=lambda address,size:bytes(self.memory[address+i] for i in range(size))
        self.write(self.root['address']+128,struct.pack('<Qii',0x40000,2,2))
        self.write(0x40000,struct.pack('<QQ',*(o['address'] for o in self.slots)))
        for index,(prompt,button,tree,slot) in enumerate(zip(self.prompts,self.buttons,self.trees,self.slots)):
            for obj,name,value in ((prompt,'WidgetTree',tree),(tree,'RootWidget',button),
                                   (prompt,'P_Btn_Interaction',button),(slot,'Parent',self.root),(slot,'Content',prompt)):
                self.links[obj['address'],name]=value
            self.write(prompt['address']+968,bytes((197 if index==0 else 200,)))
            raw=bytearray(24);raw[0]=2;struct.pack_into('<Q',raw,8,123);raw[16]=9
            self.write(prompt['address']+976,raw)

    def write(self,address,raw):self.memory.update((address+i,value) for i,value in enumerate(raw))

    def matches(self):
        with patch('aion.interaction_widgets.widget_availability',
                   side_effect=lambda schema,widget,*args:{'available':widget['index'] not in self.hidden}):
            return matching_interaction_prompts(self.registry,self.schema,self.root,197,(2,123,9),{},[])

    def test_exact_action_and_key_in_visible_tree(self):
        matches=self.matches()
        self.assertEqual(matches[0]['widget_identity'],(1,101))
        self.assertEqual(matches[0]['button_identity'],(3,103))

    def test_hidden_ancestor_or_disabled_button_cannot_authorize(self):
        for hidden in ({0},{1},{3}):
            self.hidden=hidden
            with self.subTest(hidden=hidden):self.assertEqual(self.matches(),())

    def test_duplicate_matching_prompts_are_rejected(self):
        self.write(self.prompts[1]['address']+968,b'\xc5')
        with self.assertRaises(ReflectionError):self.matches()

    def test_inactive_switcher_page_is_not_considered(self):
        self.root['classes']=('Widget','PanelWidget','WidgetSwitcher')
        self.write(self.root['address']+160,struct.pack('<i',1))
        self.write(self.prompts[1]['address']+968,b'\xc5')
        self.assertEqual(self.matches()[0]['widget_identity'],(2,102))

    def test_no_active_switcher_page_has_no_prompt(self):
        self.root['classes']=('Widget','PanelWidget','WidgetSwitcher')
        self.write(self.root['address']+160,struct.pack('<i',-1))
        self.assertEqual(self.matches(),())

    def test_detached_button_is_not_accepted(self):
        self.links[self.prompts[0]['address'],'P_Btn_Interaction']=self.buttons[1]
        self.assertEqual(self.matches(),())

    def test_cycle_and_wrong_slot_owner_are_rejected(self):
        self.links[self.slots[0]['address'],'Content']=self.root
        with self.assertRaises(ReflectionError):self.matches()
        self.links[self.slots[0]['address'],'Content']=self.prompts[0]
        self.links[self.slots[0]['address'],'Parent']=self.prompts[0]
        with self.assertRaises(ReflectionError):self.matches()


class SlateAvailabilityTests(unittest.TestCase):
    def test_enabled_flag_must_be_boolean_and_visibility_consistent(self):
        schema=Mock()
        widget={'address':0x10000}
        def read(address,size):
            if address==widget['address']+272:return struct.pack('<QQ',0x20000,0x30000)
            return bytes((1,self.enabled))
        schema.read.side_effect=read
        with patch('aion.target_code.widget_visibility',return_value={
            'slate_source':'primary','locally_visible':True,'native_predicate_validated':True}):
            for self.enabled in (0,1):
                self.assertEqual(widget_availability(schema,widget,{},[])['available'],bool(self.enabled))
            self.enabled=2
            with self.assertRaises(ReflectionError):widget_availability(schema,widget,{},[])
