import math,struct,unittest
from aion.native_positions import position_pair,read_position_pair
from unittest.mock import Mock,patch
from aion.reflection_fields import ReflectionError


class PositionPairTests(unittest.TestCase):
    def test_independent_position_values_agree(self):
        raw=struct.pack('<3d',1234.5,-6789,20)
        self.assertEqual(position_pair(raw,raw),(1234.5,-6789,20))
    def test_nonfinite_coordinate_rejected(self):
        raw=struct.pack('<3d',math.nan,0,0)
        with self.assertRaises(ReflectionError):position_pair(raw,raw)
    def test_inconsistent_cached_transform_rejected(self):
        with self.assertRaises(ReflectionError):position_pair(struct.pack('<3d',0,0,0),struct.pack('<3d',10,0,0))
    def test_float32_blob_not_mistaken_for_double64_vector(self):
        with self.assertRaises(ReflectionError):position_pair(struct.pack('<3f',1,2,3),struct.pack('<3f',1,2,3))


class PositionSamplingTests(unittest.TestCase):
    def test_transient_mismatch_is_resampled(self):
        a=struct.pack('<3d',0,0,0);b=struct.pack('<3d',10,0,0)
        reader=Mock(side_effect=[a,b,b,b])
        with patch('aion.native_positions.time.sleep'):
            self.assertEqual(read_position_pair(reader,1,2),(10,0,0))
        self.assertEqual(reader.call_count,4)

    def test_persistent_mismatch_is_still_rejected(self):
        a=struct.pack('<3d',0,0,0);b=struct.pack('<3d',10,0,0)
        reader=Mock(side_effect=[a,b]*3)
        with patch('aion.native_positions.time.sleep'),self.assertRaises(ReflectionError):
            read_position_pair(reader,1,2)
        self.assertEqual(reader.call_count,6)

    def test_nonfinite_is_not_retried(self):
        a=struct.pack('<3d',math.nan,0,0)
        reader=Mock(return_value=a)
        with self.assertRaises(ReflectionError):read_position_pair(reader,1,2)
        self.assertEqual(reader.call_count,2)
