"""Somente leitura: estados de animacao durante voo manual normal.
Nao instancia transportes nem envia entradas, movimento ou coleta.
"""
import argparse
import json
import math
import struct
import time
from datetime import datetime
from pathlib import Path
from probe_anim_compare import AnimRegistry, layout, read_values, disable_quick_edit
from probe_pathfind import find_pid
from aion.macro_reader import MacroReader
from aion.native_player import observe_player, RegistryChanged
from aion.reflection_fields import ReflectionSchema, ReflectionChanged

BASE = Path(__file__).resolve().parent
REFLECTION_BUDGET = 2 << 20

def posture_schema(registry):
    return ReflectionSchema(registry,max_bytes=REFLECTION_BUDGET)

def describe(reader):
    with reader.process(16 << 20) as process:
        registry=AnimRegistry(process,reader.roots)
        pawn=registry.object(observe_player(process,reader.roots)['roles']['player']['address'])
        schema=posture_schema(registry)
        mesh=schema.linked(pawn,'Character','Mesh')
        anim=schema.linked(mesh,'SkeletalMeshComponent','AnimScriptInstance')
        cmc=schema.linked(pawn,'Character','CharacterMovement')
        root=schema.linked(pawn,'Actor','RootComponent')
        objects={'anim':anim,'pawn':pawn,'cmc':cmc,'root':root,'mesh':mesh}
        fields={}
        for name,obj in objects.items():
            if obj is None:
                continue
            if name=='mesh':
                fields[name]=[]
                continue
            stop=('Object',) if name=='anim' else ('Actor','ActorComponent')
            fields[name]=layout(process,registry,schema,obj,stop_at=stop)
        registry.verify()
        return objects,fields

def component_translation(process,registry,obj):
    scene=next((entry for entry in registry.ancestry(obj) if entry['name']=='SceneComponent'),None)
    if scene is None or scene['size']!=720:
        raise ValueError('Layout de SceneComponent nao validado.')
    raw=process.read(obj['address']+656,24)
    point=struct.unpack('<3d',raw)
    if not all(math.isfinite(value) for value in point):
        raise ValueError('Transform de componente nao finito.')
    return list(point)

def capture(reader,objects,fields):
    with reader.process(16 << 20) as process:
        registry=AnimRegistry(process,reader.roots)
        current=observe_player(process,reader.roots)['roles']['player']
        pawn=objects['pawn']
        if (current['index'],current['serial'])!=(pawn['index'],pawn['serial']):
            raise ValueError('Personagem mudou; interrompido.')
        result={}
        for part,obj in objects.items():
            if obj is None:
                continue
            actual=registry.object(obj['address'])
            if (actual['index'],actual['serial'])!=(obj['index'],obj['serial']):
                raise ValueError('Objeto de animacao/movimento mudou; interrompido.')
            values=read_values(process,obj['address'],fields[part])
            # Preserve full vectors as well as their magnitudes.
            vectors={name:list(struct.unpack('<3d',process.read(obj['address']+offset,24)))
                     for name,kind,offset,mask in fields[part] if kind=='Vector'}
            result[part]={'values':values,'vectors':vectors}
            if part in ('root','mesh'):
                result[part]['component_world_translation']=component_translation(process,registry,obj)
        result['auto_state']=process.read(pawn['address']+0x1760,1)[0]
        registry.verify()
    state=reader.flight_state()
    if tuple(state['player_identity'])!=(pawn['index'],pawn['serial']):
        raise ValueError('Personagem mudou entre observacoes.')
    result['movement_mode']=state['movement']['MovementMode']
    result['position']=state['position']['position']
    return result

def wait_manual_flight(reader, timeout=45.0):
    deadline=time.monotonic()+timeout
    stable=0;identity=None
    while time.monotonic()<deadline:
        try:
            state=reader.flight_state()
        except (RegistryChanged,ReflectionChanged):
            stable=0
            time.sleep(0.1)
            continue
        current=(state['session'],tuple(state['player_identity']))
        if current!=identity:
            stable=0;identity=current
        stable=stable+1 if state['movement']['MovementMode']==5 else 0
        if stable>=3:
            return state
        time.sleep(0.1)
    raise RuntimeError('Nao foi observado voo manual sustentado. Nenhum movimento foi enviado pelo diagnostico.')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--label',choices=('manual','bot'),default='manual')
    args=parser.parse_args()
    disable_quick_edit()
    reader=MacroReader(BASE,find_pid(),None)
    print('>>> PREPARACAO: '+('aguardando o voo do teste existente' if args.label=='bot' else 'entre em VOO MANUAL no jogo')+' (ate 45 segundos).',flush=True)
    print('A contagem da captura so comeca depois de confirmar o modo de voo.',flush=True)
    wait_manual_flight(reader)
    for attempt in range(3):
        try:
            objects,fields=describe(reader)
            break
        except (RegistryChanged,ReflectionChanged):
            if attempt==2:
                raise
            time.sleep(0.05)
    folder=BASE/'native_analysis';folder.mkdir(exist_ok=True)
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S')
    out=folder/('flight_posture_'+args.label+'_'+stamp+'.json')
    result={'scope':'read_only_flight_posture','label':args.label,'session':reader.session,'duration_seconds':20,
            'objects':{name:{key:value for key,value in obj.items() if key in ('address','index','serial','class_name')}
                       for name,obj in objects.items() if obj},'fields':fields,'samples':[],'transient_errors':[]}
    if args.label=='manual':
        print('>>> AGORA: voe MANUALMENTE de forma normal por 20 segundos.',flush=True)
        print('Passe alguns segundos parado no ar, depois voe para frente e suba um pouco.',flush=True)
        print('Nao execute TesteColetaVoo junto. Este diagnostico somente le.',flush=True)
    else:
        print('Observando a postura do teste por 20 segundos, sem enviar nenhum comando.',flush=True)
    start=time.monotonic()
    try:
        while time.monotonic()-start<20:
            try:
                row=capture(reader,objects,fields)
                row['t']=round(time.monotonic()-start,3)
                result['samples'].append(row)
            except (RegistryChanged,ReflectionChanged) as exc:
                result['transient_errors'].append({'t':round(time.monotonic()-start,3),'error':str(exc)})
            time.sleep(0.2)
    except Exception as exc:
        result['error']=str(exc)
        raise
    finally:
        out.write_text(json.dumps(result,indent=1,default=str),encoding='utf-8')
        (folder/('flight_posture_'+args.label+'_latest.json')).write_text(json.dumps({'file':out.name}),encoding='utf-8')
        flying=sum(row['movement_mode']==5 for row in result['samples'])
        print('Final:',len(result['samples']),'amostras;',flying,'em voo. Salvo em',out)

if __name__=='__main__':
    main()
