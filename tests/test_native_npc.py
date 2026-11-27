import json,struct,unittest
from pathlib import Path
from aion.native_npc import decode_npc_row
from aion.npc_layout import validate_npc_layout
from aion.reflection_fields import ReflectionError


class NpcRowTests(unittest.TestCase):
    def setUp(self):
        self.raw=bytearray(236);struct.pack_into('<I',self.raw,8,123);struct.pack_into('<i',self.raw,56,45)
        self.raw[60]=1;self.raw[65]=6;self.raw[84]=1
        labels={'NpcType':[(1,'ENpcType::Monster'),(2,'ENpcType::Citizen')],
            'NpcSubType':[(0,'ENpcSubType::None')],'NpcCreatureType':[(0,'ENpcCreatureType::None')],
            'RelationshipEntity':[(6,'ERelationshipEntity::Monster'),(12,'ERelationshipEntity::Monster_PCFriendly')],
            'NpcTargetAble':[(0,'ENpcTargetAble::Able')],'FunctionType':[(0,'EFunctionType::None')]}
        self.enums={key:{'entries':[{'value_decimal':str(value),'name':name} for value,name in entries]} for key,entries in labels.items()}
    def test_base_monster_criterion_does_not_claim_current_hostility(self):
        result=decode_npc_row(bytes(self.raw),123,self.enums)
        self.assertTrue(result['base_definition_attackable']);self.assertFalse(result['hostility_assessed'])
    def test_friendly_monster_excluded(self):
        self.raw[65]=12
        self.assertFalse(decode_npc_row(bytes(self.raw),123,self.enums)['base_definition_attackable'])
    def test_citizen_excluded(self):
        self.raw[60]=2
        self.assertFalse(decode_npc_row(bytes(self.raw),123,self.enums)['base_definition_attackable'])
    def test_invalid_boolean_rejected(self):
        self.raw[84]=2
        with self.assertRaises(ReflectionError):decode_npc_row(bytes(self.raw),123,self.enums)
    def test_mismatched_native_id_rejected(self):
        with self.assertRaises(ReflectionError):decode_npc_row(bytes(self.raw),124,self.enums)
    def test_unknown_relationship_rejected(self):
        self.raw[65]=255
        with self.assertRaises(ReflectionError):decode_npc_row(bytes(self.raw),123,self.enums)


class NpcLayoutTests(unittest.TestCase):
    def setUp(self):
        self.definition=json.loads((Path(__file__).resolve().parents[1]/'npc_layout.json').read_text('utf-8'))
        self.raw=bytearray(bytes.fromhex(self.definition['expected']))
    def capture(self):
        return validate_npc_layout(lambda rva,size:bytes(self.raw),427864064,self.definition['old_rva'],self.definition)
    def test_original_operand_contract(self):
        self.assertEqual(self.capture()['info'],9944)
    def test_updated_offsets_must_match_every_use(self):
        for offsets in self.definition['fields'].values():
            for offset in offsets:struct.pack_into('<i',self.raw,offset,struct.unpack_from('<i',self.raw,offset)[0]+112)
        self.assertEqual(self.capture()['cache'],10336)
    def test_single_disagreeing_operand_rejected(self):
        struct.pack_into('<i',self.raw,self.definition['fields']['cache'][0],10336)
        with self.assertRaises(ReflectionError):self.capture()
    def test_changed_instruction_rejected(self):
        self.raw[0]^=1
        with self.assertRaises(ReflectionError):self.capture()
