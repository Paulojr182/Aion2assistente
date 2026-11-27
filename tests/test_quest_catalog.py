import json
from pathlib import Path
import struct
import unittest
from aion.quest_catalog import QUEST_FIELDS,decode_quest_definition
from aion.quest_records import QuestRecordsError


class QuestDefinitionTests(unittest.TestCase):
    def setUp(self):
        self.raw=bytearray(240);struct.pack_into('<QI',self.raw,0,0x123400,71)
        self.enums={}
        for name,(kind,offset,declaration) in QUEST_FIELDS.items():
            if kind=='NameProperty':struct.pack_into('<II',self.raw,offset,23,2)
            if declaration:
                self.raw[offset]=3
                self.enums[declaration]={'name':declaration,'entries':[
                    {'name':declaration+'::Observed','value_decimal':'3'}]}
        struct.pack_into('<i',self.raw,24,15)
        struct.pack_into('<I',self.raw,104,999)

    def decode(self):return decode_quest_definition(bytes(self.raw),71,0x123400,lambda i:'QuestName',self.enums)

    def test_observed_fields_preserve_name_identity_without_claiming_state(self):
        row=self.decode()
        self.assertEqual((row.name.index,row.name.number,row.name.symbol),(23,2,'QuestName'))
        self.assertEqual(row.acquisition_map_id,999)
        self.assertEqual(row.unlock_level,15)
        self.assertEqual(row.race.symbol,'ERace::Observed')
        self.assertFalse(row.runtime_status_classified)
        self.assertFalse(row.localized_title_observed)

    def test_field_contract_matches_static_original_evidence(self):
        path=Path(__file__).resolve().parents[1]/'native_analysis/quest_catalog_constants.json'
        constants=json.loads(path.read_text('utf8'))['steam_host.retail_quest_definitions']['constants']
        fields=next(c for c in constants if isinstance(c,dict) and c.get('container')=='D' and 'AcquireMapId' in c['keys'])
        self.assertEqual(QUEST_FIELDS,{k:tuple(v['items']) for k,v in zip(fields['keys'],fields['values'])})

    def test_wrong_table_join_or_vtable_is_rejected(self):
        for offset in (0,8):
            with self.subTest(offset=offset):
                before=self.raw[offset];self.raw[offset]^=1
                with self.assertRaises(QuestRecordsError):self.decode()
                self.raw[offset]=before

    def test_unknown_or_missing_enum_cannot_be_inferred(self):
        self.raw[20]=4
        with self.assertRaises(QuestRecordsError):self.decode()
        self.raw[20]=3;self.enums.pop('ERace')
        with self.assertRaises(QuestRecordsError):self.decode()

    def test_ambiguous_enum_or_wrong_declaration_is_rejected(self):
        for entry in ({'name':'ERace::Alias','value_decimal':'3'},
                      {'name':'Other::Observed','value_decimal':'4'}):
            with self.subTest(entry=entry):
                self.enums['ERace']['entries'].append(entry)
                with self.assertRaises(QuestRecordsError):self.decode()
                self.enums['ERace']['entries'].pop()

    def test_truncated_row_is_rejected(self):
        self.raw.pop()
        with self.assertRaises(QuestRecordsError):self.decode()
