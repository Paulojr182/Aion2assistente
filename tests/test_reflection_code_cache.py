from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from aion.reflection_fields import ReflectionSchema,ReflectionError


class ObservationCodeCacheTests(unittest.TestCase):
    def setUp(self):
        self.raw=b'ABC'
        process=SimpleNamespace(base=0x10000,image_size=4096,read=Mock(side_effect=lambda address,size:self.raw[:size]))
        self.schema=ReflectionSchema(SimpleNamespace(process=process,names=None))

    def test_repeated_code_read_is_cached_but_changed_code_fails_final_verification(self):
        self.assertEqual(self.schema.read_code(0x10000,3),b'ABC')
        self.assertEqual(self.schema.read_code(0x10000,3),b'ABC')
        self.assertEqual(self.schema.process.read.call_count,1)
        self.raw=b'XYZ'
        with self.assertRaises(ReflectionError):self.schema.verify()

    def test_noncode_reads_are_still_fresh_and_consistency_checked(self):
        self.schema.read(0x20000,3);self.raw=b'XYZ'
        with self.assertRaises(ReflectionError):self.schema.read(0x20000,3)

    def test_cache_cannot_read_outside_the_module(self):
        with self.assertRaises(ReflectionError):self.schema.read_code(0x20000,3)
