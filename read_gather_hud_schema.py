"""Read-only inspection of the current gather HUD's animation-array metadata."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import struct
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry,observe_player
from aion.reflection_fields import ReflectionSchema
from aion.native_target import hud_roots
from aion.native_gather_progress import HUD_GATHER_PROGRESS_LAYOUTS
from aion.name_pool import pointer


def run(reader):
    with reader.process(8388608) as process:
        player=observe_player(process,reader.roots)
        registry=ObjectRegistry(process,reader.roots);schema=ReflectionSchema(registry,max_bytes=2097152)
        registry.allow_widgets(player['roles']['player']['class_address'])
        game=registry.object(player['roles']['game_instance']['address'])
        roots=hud_roots(registry,schema,game)
        if len(roots)!=1:raise ValueError('HUD root unavailable')
        root=roots[0]
        offset=HUD_GATHER_PROGRESS_LAYOUTS.get(root['class_size'])
        if root['class_name']!='HUD_Layer_C' or offset is None:raise ValueError('HUD layout unknown')
        widget=schema.linked(root,'HUD_Layer_C','GatherProgress',offset)
        field=schema.field(widget,'UserWidget','ActiveSequencePlayers')
        report={'session':process.session,'widget':widget,'field':asdict(field),
            'field_bytes':schema.read(field.address,160).hex(),'candidates':[],
            'game_actions_executed':False}
        for offset in (112,120,128,136):
            value=struct.unpack('<Q',schema.read(field.address+offset,8))[0]
            row={'offset':offset,'pointer':value}
            try:
                raw=schema.read(pointer(value),128)
                type_address,owner=struct.unpack_from('<QQ',raw,8)
                row.update(raw=raw.hex(),owner=owner,type_info=schema.type_info(type_address),
                    name=schema.name(raw[32:40]),count=struct.unpack_from('<i',raw,48)[0],
                    stride=struct.unpack_from('<i',raw,52)[0],field_offset=struct.unpack_from('<i',raw,68)[0])
                declared=struct.unpack_from('<Q',raw,112)[0]
                if declared:row['declared_class']=registry.class_info(declared)['name']
            except (OSError,ValueError) as exc:row['error']=str(exc)
            report['candidates'].append(row)
        report['sequence_arrays']=[];seen=set()
        for name in ('ActiveSequencePlayers','StoppedSequencePlayers'):
            array={'name':name,'players':[]}
            try:
                afield=schema.field(widget,'UserWidget',name)
                storage,count,capacity=struct.unpack('<Qii',schema.read(widget['address']+afield.offset,16))
                array.update(offset=afield.offset,count=count,capacity=capacity)
                if not 0<=count<=capacity<=128:raise ValueError('Animation array outside bounds')
                for i in range(min(count,8)):
                    address=struct.unpack('<Q',schema.read(storage+i*8,8))[0]
                    if address in seen:continue
                    seen.add(address);obj=registry.object(address);item={'object':obj}
                    raw=process.read(address,min(obj['class_size'],1024));item['raw']=raw.hex()
                    item['raw_snapshot_consistency_verified']=False
                    info=registry.class_info(obj['class_address'])
                    fields=schema.own_fields(obj['class_address'],info['size'],struct.unpack_from('<Q',info['raw'],80)[0])
                    item['fields']=[{'name':f.name,'kind':f.kind,'offset':f.offset,'stride':f.stride} for f in fields]
                    item['interfaces']=[]
                    for off in (40,48,56):
                        vt=struct.unpack_from('<Q',raw,off)[0]
                        if process.base<=vt<=process.base+process.image_size-72:
                            getter=struct.unpack('<Q',schema.read(vt+64,8))[0]
                            if process.base<=getter<=process.base+process.image_size-64:
                                item['interfaces'].append({'offset':off,'vtable_rva':vt-process.base,
                                    'getter_rva':getter-process.base,'getter_code':schema.read(getter,64).hex()})
                    array['players'].append(item)
            except (OSError,ValueError) as exc:array['error']=str(exc)
            report['sequence_arrays'].append(array)
        schema.verify();registry.verify()
        return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',type=int,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    try:
        report=run(MacroReader(Path(__file__).resolve().parent,args.pid,None));report['ok']=True
    except (OSError,ValueError,RuntimeError) as exc:
        report={'ok':False,'error':str(exc),'game_actions_executed':False}
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(report,ensure_ascii=True))
    return 0 if report['ok'] else 1


if __name__=='__main__':raise SystemExit(main())
