import struct,unittest
from types import SimpleNamespace
from aion.reflection_fields import ReflectionSchema,ReflectionError


class SchemaMemory:
    def __init__(self):
        self.base=0x10000;self.image_size=0x30000;self.memory=bytearray(self.image_size)
        self.owner=0x11000;self.instance=0x12000;self.property=0x14000;self.type=0x15000
        self.vtable=0x16000;self.function=0x17000;self.target=0x18000
        self.names_map={1:'RootComponent',2:'ObjectProperty'}
        self.names=SimpleNamespace(resolve=lambda index:self.names_map[index])
        self.process=self
        raw=bytearray(96);struct.pack_into('<Q',raw,80,self.property)
        self.info={'name':'Actor','size':832,'raw':bytes(raw),'parent':0}
        self.pack(self.property,'<QQQQ',self.vtable,self.type,self.owner|1,0)
        self.pack(self.property+32,'<II',1,0);self.pack(self.property+48,'<ii',1,8)
        self.pack(self.property+68,'<i',448)
        self.pack(self.type,'<II',2,0);self.pack(self.type+8,'<QQI',1,67207169,0)
        self.pack(self.vtable+120,'<QQ',self.function,self.function)
        self.write(self.function,b'\x32\xc0\xc3');self.pack(self.instance+448,'<Q',self.target)
        self.object_={'address':self.instance,'class_address':self.owner}
    def write(self,address,value):
        offset=address-self.base;self.memory[offset:offset+len(value)]=value
    def pack(self,address,fmt,*values):self.write(address,struct.pack(fmt,*values))
    def read(self,address,size):
        offset=address-self.base
        if offset<0 or offset+size>len(self.memory):raise OSError('Outside schema fixture')
        return bytes(self.memory[offset:offset+size])
    def class_info(self,address):
        if address!=self.owner:raise ValueError('Unknown class')
        return self.info
    def object(self,address):return {'address':address,'class_name':'SceneComponent'}


class ReflectionTests(unittest.TestCase):
    def setUp(self):self.fixture=SchemaMemory();self.schema=ReflectionSchema(self.fixture)
    def test_reflected_pointer_has_expected_type_and_extent(self):
        target=self.schema.linked(self.fixture.object_,'Actor','RootComponent',448)
        self.assertEqual(target['address'],self.fixture.target)
        self.schema.verify()
    def test_wrong_owner_rejected(self):
        self.fixture.pack(self.fixture.property+16,'<Q',0x20001)
        with self.assertRaises(ReflectionError):self.schema.field(self.fixture.object_,'Actor','RootComponent')
    def test_cycle_rejected(self):
        self.fixture.pack(self.fixture.property+24,'<Q',self.fixture.property)
        with self.assertRaises(ReflectionError):self.schema.field(self.fixture.object_,'Actor','RootComponent')
    def test_property_outside_class_rejected(self):
        self.fixture.pack(self.fixture.property+68,'<i',900)
        with self.assertRaises(ReflectionError):self.schema.field(self.fixture.object_,'Actor','RootComponent')
    def test_reviewed_offset_still_required(self):
        with self.assertRaises(ReflectionError):self.schema.linked(self.fixture.object_,'Actor','RootComponent',449)
    def test_custom_accessor_not_executed_or_accepted(self):
        self.fixture.write(self.fixture.function,b'\xb0\x01\xc3')
        with self.assertRaises(ReflectionError):self.schema.linked(self.fixture.object_,'Actor','RootComponent',448)
    def test_function_pointer_outside_image_rejected(self):
        self.fixture.pack(self.fixture.vtable+120,'<QQ',0x7fff0000,0x7fff0000)
        with self.assertRaises(ReflectionError):self.schema.linked(self.fixture.object_,'Actor','RootComponent',448)
    def test_changed_metadata_rejected(self):
        self.schema.field(self.fixture.object_,'Actor','RootComponent')
        self.fixture.pack(self.fixture.property+68,'<i',456)
        with self.assertRaises(ReflectionError):self.schema.verify()

    def test_base_class_alignment_padding_is_not_array_dimension(self):
        self.fixture.pack(self.fixture.property+44,'<I',0x7fffffff)
        target=self.schema.linked(self.fixture.object_,'Actor','RootComponent',448)
        self.assertEqual(target['address'],self.fixture.target)

    def test_zero_array_dimension_rejected_at_confirmed_offset(self):
        self.fixture.pack(self.fixture.property+48,'<i',0)
        with self.assertRaises(ReflectionError):self.schema.field(self.fixture.object_,'Actor','RootComponent')


class VectorSchemaMemory(SchemaMemory):
    def __init__(self):
        super().__init__()
        self.scene_owner=0x11100;self.vector_property=0x14100;self.vector=0x19000
        self.names_map.update({11:'RelativeLocation',12:'StructProperty',13:'DoubleProperty',
                               14:'Vector',15:'X',16:'Y',17:'Z'})
        scene=bytearray(96);struct.pack_into('<Q',scene,80,self.vector_property)
        self.scene_info={'name':'SceneComponent','size':720,'raw':bytes(scene),'parent':0}
        self.component={'address':self.target,'class_address':self.scene_owner}
        self.pack(0x15100,'<II',12,0);self.pack(0x15200,'<II',13,0)
        self.make_property(self.vector_property,self.scene_owner,0x15100,11,328,24,0)
        # The generic property's links occupy the region after its 72-byte
        # observed header. Struct-specific metadata follows the full base.
        self.pack(self.vector_property+72,'<Q',self.property)
        self.pack(self.vector_property+112,'<Q',self.vector)
        self.pack(self.vector+24,'<II',14,0);self.pack(self.vector+80,'<Q',0x1a000)
        self.pack(self.vector+88,'<ii',24,8)
        for i,name_id in enumerate((15,16,17)):
            following=0x1a000+(i+1)*128 if i<2 else 0
            self.make_property(0x1a000+i*128,self.vector,0x15200,name_id,i*8,8,following)
    def make_property(self,address,owner,type_,name,offset,stride,following):
        self.pack(address,'<QQQQ',self.vtable,type_,owner|1,following)
        self.pack(address+32,'<II',name,0);self.pack(address+48,'<ii',1,stride)
        self.pack(address+68,'<i',offset)
    def class_info(self,address):
        return self.scene_info if address==self.scene_owner else super().class_info(address)
    def object(self,address):
        return {'address':address,'class_name':'ScriptStruct' if address==self.vector else 'SceneComponent'}


class VectorSchemaTests(unittest.TestCase):
    def setUp(self):self.fixture=VectorSchemaMemory();self.schema=ReflectionSchema(self.fixture)
    def test_vector_descriptor_follows_full_property_base(self):
        field=self.schema.vector_metadata(self.fixture.component)
        self.assertEqual(field.offset,328)
        self.schema.verify()
    def test_wrong_vector_struct_extent_rejected(self):
        self.fixture.pack(self.fixture.vector+88,'<ii',12,4)
        with self.assertRaises(ReflectionError):self.schema.vector_metadata(self.fixture.component)
    def test_float32_member_not_accepted_as_double64(self):
        self.fixture.pack(0x1a000+52,'<i',4)
        with self.assertRaises(ReflectionError):self.schema.vector_metadata(self.fixture.component)
