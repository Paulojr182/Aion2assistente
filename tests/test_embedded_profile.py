import copy
import json
import unittest
import zlib
import recover_embedded_profile as recovery


class EmbeddedProfileTests(unittest.TestCase):
    def bundle(self, *, trailing=b'', size_delta=0):
        profile={'image_sha256':'a'*64,'binary':'OwnedTest.dll','schema':1}
        raw=json.dumps(profile).encode()
        key=bytes(32);nonce=bytes(12)
        identity=recovery.hashlib.sha256(recovery.PROFILE_PATH).digest()
        size=len(raw)+size_delta
        aad=recovery.AAD_PREFIX+identity+size.to_bytes(8,'little')
        cipher=recovery.AESGCM(key).encrypt(nonce,zlib.compress(raw)+trailing,aad)
        binary=lambda value:{'bytes_type':'b','hex':value.hex()}
        constants=[{} for _ in range(19)]
        constants[14]={'container':'D','keys':[binary(identity)],'values':[
            {'container':'T','items':[binary(nonce),binary(cipher),size]}]}
        constants[15]=binary(key)
        return constants,profile

    def test_owned_resource_is_authenticated_and_parsed_as_data(self):
        constants,profile=self.bundle()
        result,raw=recovery.decode_profile_resource(constants)
        self.assertEqual(result,profile)
        self.assertEqual(json.loads(raw),profile)

    def test_ciphertext_tampering_is_rejected(self):
        constants,_=self.bundle()
        record=constants[14]['values'][0]['items'][1]
        raw=bytearray.fromhex(record['hex']);raw[-1]^=1;record['hex']=raw.hex()
        with self.assertRaises(ValueError):recovery.decode_profile_resource(constants)

    def test_duplicate_resource_identity_is_rejected(self):
        constants,_=self.bundle()
        constants[14]['keys']*=2;constants[14]['values']*=2
        with self.assertRaises(ValueError):recovery.decode_profile_resource(constants)

    def test_excess_or_incorrect_uncompressed_size_is_rejected(self):
        for changes in ({'trailing':b'extra'},{'size_delta':1},{'size_delta':-1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                constants,_=self.bundle(**changes)
                recovery.decode_profile_resource(constants)
