"""Recover only the bundled native profile as data; never runs the original app.

The resource layout/AAD are grounded in core.embedded_resources constants.
Keys remain in memory and are never printed or written to analysis artifacts.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import zlib
from aion.constant_blob import ConstantBlob

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE/'analysis_deps'))
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag

PROFILE_PATH = b'native/runtime/profile.json'
AAD_PREFIX = b'Aion2Resource-AES256GCM-v1\0'


def decode_profile_resource(constants):
    identity = hashlib.sha256(PROFILE_PATH).digest()
    packed, key_record = constants[14], constants[15]
    if (packed.get('container') != 'D' or key_record.get('bytes_type') not in ('b','c','B')):
        raise ValueError('Formato do recurso compilado não reconhecido.')
    keys, values = packed['keys'], packed['values']
    if len(keys) != len(values) or len(keys) > 64:
        raise ValueError('Índice de recursos inválido.')
    matches = [value for key,value in zip(keys,values) if bytes.fromhex(key['hex']) == identity]
    if len(matches) != 1 or matches[0].get('container') != 'T':
        raise ValueError('Perfil compilado ausente ou duplicado.')
    nonce_record, cipher_record, size = matches[0]['items']
    key = bytes.fromhex(key_record['hex'])
    nonce, cipher = bytes.fromhex(nonce_record['hex']), bytes.fromhex(cipher_record['hex'])
    if (len(key) != 32 or len(nonce) != 12 or not 16 <= len(cipher) <= 16777216
            or type(size) is not int or not 0 < size <= 16777216):
        raise ValueError('Tamanho de recurso, chave ou nonce inválido.')
    aad = AAD_PREFIX+identity+size.to_bytes(8,'little')
    try:compressed = AESGCM(key).decrypt(nonce,cipher,aad)
    except InvalidTag as exc:raise ValueError('Recurso de perfil não autenticado.') from exc
    decoder = zlib.decompressobj()
    raw = decoder.decompress(compressed,size+1)
    if (len(raw) != size or not decoder.eof or decoder.unconsumed_tail or decoder.unused_data):
        raise ValueError('Perfil incompleto ou conteúdo excedente.')
    profile = json.loads(raw.decode('utf-8-sig'))
    if (not isinstance(profile,dict) or not re.fullmatch('[0-9a-f]{64}',profile.get('image_sha256',''))
            or not re.fullmatch('[A-Za-z0-9_.-]+\\.dll',profile.get('binary',''))):
        raise ValueError('Perfil de runtime inválido.')
    return profile, raw


def recover_profile(image):
    raw = Path(image).read_bytes()
    marker = b'.customer_assets\0'
    start = raw.find(marker)
    if start < 0 or raw.find(marker,start+1) >= 0:
        raise ValueError('Registro de recursos ausente ou ambíguo.')
    offset = start+len(marker)
    size = int.from_bytes(raw[offset:offset+4],'little')
    if not 0 < size <= 16777216 or offset+4+size > len(raw):
        raise ValueError('Registro de recursos truncado ou excessivo.')
    constants = ConstantBlob(raw[offset+4:offset+4+size]).decode()
    profile, decoded = decode_profile_resource(constants)
    return profile, {'method':'static_authenticated_resource_read', 'executed_original':False,
        'game_actions_executed':False, 'source_sha256':hashlib.sha256(raw).hexdigest(),
        'profile_sha256':hashlib.sha256(decoded).hexdigest(), 'profile_bytes':len(decoded)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    profile,report=recover_profile(args.image)
    args.output.write_text(json.dumps(profile,indent=2,ensure_ascii=True),encoding='utf-8')
    args.output.with_suffix('.evidence.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report))
    return 0


if __name__=='__main__':raise SystemExit(main())
