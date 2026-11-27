from pathlib import Path
import json,unittest,struct
from dataclasses import replace
from aion.metadata_templates import InstructionTemplate,metadata_roots,recover_templates,MetadataRecoveryError
from aion.metadata_templates import diagnostic_read_roots


class TemplateTests(unittest.TestCase):
    def setUp(self):
        data=json.loads((Path(__file__).resolve().parents[1]/'metadata_templates.json').read_text())
        self.templates=tuple(InstructionTemplate(v['name'],v['old_rva'],bytes.fromhex(v['expected']),
             tuple(tuple(p) for p in v['operands']),0) for v in data)
        self.targets={t.name:t.targets(t.expected,t.old_rva,426696704) for t in self.templates}
        self.anchors={t.name:t.old_rva for t in self.templates}

    def test_exact_original_evidence_recovers_original_roots(self):
        roots=metadata_roots(self.targets,self.anchors,426696704)
        self.assertEqual(roots,{'name_pool_rva':252773248,'registry_rva':247892240,
            'global_weak_rva':254680776,'default_accessor_rva':65346224})

    def test_only_relative_operands_can_change(self):
        t=self.templates[0];code=bytearray(t.expected)
        code[t.operands[0][0]]^=1
        self.assertTrue(t.pattern().fullmatch(code))
        self.assertNotEqual(t.targets(bytes(code),t.old_rva,426696704),self.targets[t.name])

    def test_instruction_changes_are_rejected(self):
        t=self.templates[0];code=bytearray(t.expected);code[0]^=1
        with self.assertRaises(MetadataRecoveryError):t.targets(bytes(code),t.old_rva,426696704)

    def test_disagreeing_registry_references_are_rejected(self):
        targets=dict(self.targets)
        targets['local_weak']=(targets['local_weak'][0]+1,targets['local_weak'][1])
        with self.assertRaises(MetadataRecoveryError):metadata_roots(targets,self.anchors,426696704)

    def test_recovery_remains_metadata_only(self):
        bodies={t.old_rva:t.expected for t in self.templates}
        result=recover_templates(lambda rva,size:bodies[rva],426696704,self.templates)
        self.assertFalse(result['gameplay_compatibility_validated'])
        self.assertFalse(result['profile_promoted'])
        self.assertFalse(result['game_actions_executed'])

    def test_budget_rejects_before_reading(self):
        calls=[]
        def reader(rva,size):calls.append(rva);return b'\0'*size
        with self.assertRaises(MetadataRecoveryError):recover_templates(reader,426696704,self.templates,max_bytes=1)
        self.assertEqual(calls,[])

    def test_code_change_between_search_and_publish_is_rejected(self):
        calls=0
        def reader(rva,size):
            nonlocal calls
            calls+=1
            return self.templates[0].expected if calls==1 else b'\0'*size
        with self.assertRaises(MetadataRecoveryError):recover_templates(reader,426696704,self.templates)

    def test_current_guard_layout_does_not_validate_old_profile(self):
        targets=dict(self.targets);names=list(targets['name_pool_accessor'])
        names[0]=names[1]-24;names[4]=names[0];targets['name_pool_accessor']=tuple(names)
        with self.assertRaises(MetadataRecoveryError):metadata_roots(targets,self.anchors,426696704)
        roots=diagnostic_read_roots(targets,426696704)
        self.assertEqual(roots['name_pool_rva'],252773248)
        self.assertNotIn('default_accessor_rva',roots)

    def test_guard_layout_change_does_not_promote_old_profile(self):
        targets=dict(self.targets);names=list(targets['name_pool_accessor'])
        names[0]=names[1]-1;names[4]=names[0];targets['name_pool_accessor']=tuple(names)
        with self.assertRaises(MetadataRecoveryError):metadata_roots(targets,self.anchors,426696704)
        self.assertNotIn('default_accessor_rva',diagnostic_read_roots(targets,426696704))

    def test_name_pool_cannot_alias_guard(self):
        targets=dict(self.targets);names=list(targets['name_pool_accessor'])
        names[0]=names[1];names[4]=names[0];targets['name_pool_accessor']=tuple(names)
        with self.assertRaises(MetadataRecoveryError):diagnostic_read_roots(targets,426696704)

    def test_partial_read_evidence_does_not_promote_profile(self):
        bodies={t.old_rva:t.expected for t in self.templates}
        names=next(t for t in self.templates if t.name=='name_pool_accessor')
        updated=bytearray(names.expected)
        pool=self.targets[names.name][1]
        for i in (0,4):
            offset,end=names.operands[i]
            struct.pack_into('<i',updated,offset,pool-24-names.old_rva-end)
        bodies[names.old_rva]=bytes(updated)
        bodies[self.anchors['default_accessor']]=b'\x90\x90\x90'
        with self.assertRaises(MetadataRecoveryError) as failure:
            recover_templates(lambda rva,size:bodies[rva],426696704,self.templates)
        evidence=failure.exception.partial
        self.assertEqual(evidence['observed_pool_guard_distance'],24)
        self.assertEqual(evidence['diagnostic_read_roots']['name_pool_rva'],pool)
        self.assertNotIn('default_accessor',evidence['anchors'])
