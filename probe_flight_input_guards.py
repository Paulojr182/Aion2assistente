"""Read-only sampling of controller+0x928/0x929 and the 0x9a8 axis vector. Never writes or invokes game code."""
import ctypes,json,struct,time
from pathlib import Path
from probe_pathfind import find_pid
from aion.macro_reader import MacroReader
from aion.native_player import ObjectRegistry
from aion.reflection_fields import ReflectionSchema
from aion.native_flight import observe_flight_state

BASE=Path(__file__).resolve().parent
PHASES=[('voo_cima_baixo','VOANDO, SEGURE W O TEMPO TODO: primeiros 5s camera para CIMA (subindo), depois 5s camera para BAIXO (descendo)')]
SECONDS=10;HZ=50
key=ctypes.windll.user32.GetAsyncKeyState

def sample(process,address,cam):
    pitch,yaw,_=struct.unpack('<3d',process.read(cam+0x3f8,24))
    raw=process.read(address+0x928,2);vec=struct.unpack('<3d',process.read(address+0x9a8,24))
    return raw[0],raw[1],vec,pitch,yaw

MODE={}
def height(reader):
    try:
        with reader.process(16777216) as p:
            st=observe_flight_state(p,reader.roots,with_position=True)
        MODE['m']=st['movement'].get('MovementMode')
        return round(st['position']['position'][2],1)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as exc:
        return 'erro: '+str(exc)

def summarize(rows):
    out={'samples':len(rows),'w_pressed':sum(r['w'] for r in rows),'space_pressed':sum(r['space'] for r in rows)}
    for i in range(3):out['axis%d_nonzero'%i]=sum(r['vec'][i]!=0 for r in rows);out['axis%d_max_abs'%i]=max([abs(r['vec'][i]) for r in rows] or [0])
    ps=[r['pitch'] for r in rows] or [0];out['pitch_min']=min(ps);out['pitch_max']=max(ps)
    for k in ('b928','b929'):out[k+'_values']=sorted({r[k] for r in rows})
    return out

def main():
    result={'read_only':True,'game_functions_called':False,'phases':{}}
    out=BASE/'native_analysis'/'flight_input_guards.json'
    print('SOMENTE LEITURA: observa os guards do avanco. Siga as instrucoes; troque para o jogo durante a contagem.',flush=True)
    try:
        reader=MacroReader(BASE,find_pid(),None);result['session']=reader.session
        ref=reader.bindings('Move_Forward')['frame_objects']['controller']
        with reader.process(16777216) as process:
            registry=ObjectRegistry(process,reader.roots)
            cam=ReflectionSchema(registry,max_bytes=2097152).linked(registry.object(ref['address']),'PlayerController','PlayerCameraManager')['address']
            for name,text in PHASES:
                input('\n'+text+'. Prepare-se e pressione ENTER aqui; voce tera 4s para voltar ao jogo...')
                time.sleep(4);print('Gravando %ds...'%SECONDS,flush=True)
                cur=registry.object(ref['address'])
                if any(cur[k]!=ref[k] for k in ('address','index','serial')):raise ValueError('Controlador mudou.')
                z0=height(reader)
                rows=[];end=time.time()+SECONDS
                while time.time()<end:
                    b928,b929,vec,pitch,yaw=sample(process,ref['address'],cam)
                    rows.append({'t':round(time.time(),3),'w':bool(key(0x57)&0x8000),'space':bool(key(0x20)&0x8000),'b928':b928,'b929':b929,'vec':vec,'pitch':round(pitch,2),'yaw':round(yaw,2)})
                    if len(rows)%12==1:rows[-1]['z']=height(reader)
                    time.sleep(1/HZ)
                s=summarize(rows);s['z_start']=z0;s['z_end']=height(reader);s['mode']=MODE.get('m')
                result['phases'][name]={'summary':s,'rows':rows}
                print(name,json.dumps(s),flush=True)
            registry.verify()
    except (OSError,ValueError,RuntimeError) as exc:
        result['error_type']=type(exc).__name__;result['error']=str(exc);print('Erro: '+str(exc),flush=True)
    finally:
        out.parent.mkdir(exist_ok=True);out.write_text(json.dumps(result,indent=1),encoding='utf-8');print('Salvo em',out,flush=True)

if __name__=='__main__':main()
