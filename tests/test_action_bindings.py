import struct,unittest
from aion.action_bindings import binding_header,delegate_header,delegate_allocation
from aion.reflection_fields import ReflectionError


class ActionBindingTests(unittest.TestCase):
    def delegate(self,event=1,serial=7):
        raw=bytearray(40);struct.pack_into('<Q',raw,0,0x20000);raw[8]=42;raw[9]=event
        struct.pack_into('<iIQ',raw,24,10,serial,0x30000);return bytes(raw)
    def test_binding_weak_reference_and_trigger_decoded(self):
        raw=bytearray(25);struct.pack_into('<iI',raw,16,11,19);raw[24]=16
        self.assertEqual(binding_header(bytes(raw)),(11,19,16))
    def test_completion_is_trigger_enum_not_boolean(self):
        self.assertEqual(delegate_header(self.delegate(16))[2],16)
    def test_started_trigger_accepted(self):
        self.assertEqual(delegate_header(self.delegate(2))[2],2)
    def test_combined_or_unknown_trigger_rejected(self):
        with self.assertRaises(ReflectionError):delegate_header(self.delegate(3))
    def test_expired_delegate_weak_identity_rejected(self):
        with self.assertRaises(ReflectionError):delegate_header(self.delegate(serial=0))
    def test_incomplete_binding_header_rejected(self):
        with self.assertRaises(ReflectionError):binding_header(bytes(24))
    def test_delegate_container_is_indirect_not_inline_in_binding(self):
        reads=[]
        def read(address,size):
            reads.append((address,size))
            if (address,size)==(0x10020,8):return struct.pack('<Q',0x20000)
            if (address,size)==(0x20000,12):return struct.pack('<Qi',0x30000,3)
            self.fail('Leitura no endereço errado para o contêiner indireto.')
        self.assertEqual(delegate_allocation(read,0x10000),(0x20000,0x30000,3))
        self.assertEqual(reads,[(0x10020,8),(0x20000,12)])
