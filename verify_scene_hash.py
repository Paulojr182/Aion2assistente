"""Whitelist-only arithmetic interpretation of the extracted native hash body.

The bytes are data. No native function, executable, DLL or game input is run.
This analysis helper requires the previously installed Capstone dependency.
"""
from pathlib import Path
import sys,json,struct,random
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent/'hexpyrion-recovery/deps'))
from capstone import Cs,CS_ARCH_X86,CS_MODE_64
from capstone.x86 import X86_OP_REG,X86_OP_IMM,X86_OP_MEM
from aion.scene_objects import decode_key

source=Path(r'C:\Users\Paulinho7\Documents\KingAion2_AtaqueAutomatico\RecuperacaoHEXPYRION\constants_all\steam_host.scene_objects_probe.json')
constants=json.loads(source.read_text(encoding='utf-8'))
code=bytes.fromhex(constants[188]['items'][0])
md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True;instructions=list(md.disasm(code,0))
assert sum(i.size for i in instructions)==len(code) and instructions[-1].mnemonic=='ret'

def native_hash(raw):
    registers={'rcx':0x10000}
    def canonical(name):
        if name in ('eax','ecx','edx'):return 'r'+name[1:]
        return name[:-1] if name in ('r8d','r9d') else name
    def get(ins,op):
        if op.type==X86_OP_IMM:return op.imm
        if op.type==X86_OP_REG:return registers.get(canonical(ins.reg_name(op.reg)),0)&((1<<(op.size*8))-1)
        if op.type==X86_OP_MEM:
            if op.mem.index or not op.mem.base:raise ValueError('Unsupported memory operand')
            address=registers[canonical(ins.reg_name(op.mem.base))]+op.mem.disp
            offset=address-0x10000
            if not 0<=offset<=24-op.size:raise ValueError('Read outside the 24-byte key')
            return int.from_bytes(raw[offset:offset+op.size],'little')
        raise ValueError('Unsupported operand')
    for ins in instructions:
        ops=ins.operands;name=ins.mnemonic
        if name=='ret':return registers['rax']&0xffffffff
        if ops[0].type!=X86_OP_REG:raise ValueError('No memory writes permitted')
        if name in ('mov','movzx'):value=get(ins,ops[1])
        elif name=='sub':value=get(ins,ops[0])-get(ins,ops[1])
        elif name=='add':value=get(ins,ops[0])+get(ins,ops[1])
        elif name=='xor':value=get(ins,ops[0])^get(ins,ops[1])
        elif name=='shl':value=get(ins,ops[0])<<get(ins,ops[1])
        elif name=='shr':value=get(ins,ops[0])>>get(ins,ops[1])
        elif name=='imul' and len(ops)==3:value=get(ins,ops[1])*get(ins,ops[2])
        else:raise ValueError('Instruction not on the arithmetic whitelist: '+name)
        registers[canonical(ins.reg_name(ops[0].reg))]=value&((1<<(ops[0].size*8))-1)
    raise ValueError('No return instruction')

rng=random.Random(20261104);vectors=[]
for tag in (1,2):
    for _ in range(128):
        payload=rng.randrange(1,1<<(32 if tag==1 else 64));extra=rng.randrange(256)
        raw=bytearray(24);raw[0]=tag;struct.pack_into('<Q',raw,8,payload);raw[16]=extra
        result=native_hash(bytes(raw));actual=decode_key(bytes(raw)).hash_u32()
        if result!=actual:raise AssertionError((tag,payload,extra,result,actual))
        vectors.append({'tag':tag,'payload':str(payload),'extra':extra,'hash':result})
(BASE/'tests/scene_hash_vectors.json').write_text(json.dumps(vectors,indent=2),encoding='utf-8')
print(json.dumps({'native_code_executed':False,'arithmetic_vectors_matched':len(vectors)}))
