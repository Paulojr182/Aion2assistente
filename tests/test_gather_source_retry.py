from contextlib import contextmanager
import unittest
from unittest.mock import patch
from aion.macro_reader import MacroReader
from aion.scene_objects import SceneChanged
from aion.metadata_templates import MetadataRecoveryError
from aion.reflection_fields import ReflectionChanged,ReflectionError


class GatherSourceReadRetryTests(unittest.TestCase):
    def setUp(self):
        self.reader=MacroReader.__new__(MacroReader)
        self.reader.gather_source_profile='verified';self.reader.base='.';self.reader.roots={}
        @contextmanager
        def process(budget):yield object()
        self.reader.process=process

    def test_scene_change_discards_first_read_and_returns_verified_replacement(self):
        report={'verified':'replacement'}
        with patch('aion.macro_reader.observe_gather_sources',side_effect=[SceneChanged('changed'),report]) as read:
            self.assertIs(self.reader.gather_sources(),report)
        self.assertEqual(read.call_count,2)

    def test_persistent_change_is_bounded(self):
        with patch('aion.macro_reader.observe_gather_sources',side_effect=SceneChanged('changed')) as read:
            with self.assertRaises(SceneChanged):self.reader.gather_sources()
        self.assertEqual(read.call_count,2)

    def test_signature_failure_is_never_retried_as_scene_instability(self):
        with patch('aion.macro_reader.observe_gather_sources',side_effect=MetadataRecoveryError('signature')) as read:
            with self.assertRaises(MetadataRecoveryError):self.reader.gather_sources()
        self.assertEqual(read.call_count,1)


class ContextReadRetryTests(unittest.TestCase):
    def setUp(self):
        self.reader=MacroReader.__new__(MacroReader)
        self.reader.contextual_anchors='verified';self.reader.base='.';self.reader.roots={}
        self.reader.visibility={};self.reader.target_definitions=[]
        @contextmanager
        def process(budget):yield object()
        self.reader.process=process

    def test_changed_bytes_require_a_complete_replacement_observation(self):
        report={'verified':'replacement'}
        with patch('aion.macro_reader.observe_contextual',side_effect=[ReflectionChanged('changed'),report]) as read:
            self.assertIs(self.reader.contextual(),report)
        self.assertEqual(read.call_count,2)

    def test_persistent_change_remains_bounded(self):
        with patch('aion.macro_reader.observe_contextual',side_effect=ReflectionChanged('changed')) as read:
            with self.assertRaises(ReflectionChanged):self.reader.contextual()
        self.assertEqual(read.call_count,2)

    def test_unreviewed_layout_is_never_retried_as_transient_change(self):
        with patch('aion.macro_reader.observe_contextual',side_effect=ReflectionError('layout')) as read:
            with self.assertRaises(ReflectionError):self.reader.contextual()
        self.assertEqual(read.call_count,1)
