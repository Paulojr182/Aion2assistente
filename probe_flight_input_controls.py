"""Passive inspection of normal forward/right controls. Never invokes game code."""
import json
from pathlib import Path
from probe_pathfind import find_pid
from aion.macro_reader import MacroReader
from analyze_macro_dispatch import observe_input_maps

BASE=Path(__file__).resolve().parent

def main():
    result={'read_only':True,'game_functions_called':False,'dispatch_approved':False,'actions':{}}
    out=BASE/'native_analysis'/'flight_input_controls.json'
    print('SOMENTE LEITURA: inspecionando controles de avanco/lateral. Nao precisa mover o personagem.',flush=True)
    try:
        reader=MacroReader(BASE,find_pid(),None)
        result['session']=reader.session
        for name,action_id in [('Move_Forward',1),('Move_Right',2)]:
            try:
                with reader.process(67108864) as process:
                    result['actions'][name]=observe_input_maps(process,controls=True,control_action_id=action_id,
                        validated_roots=reader.roots,expected_session=reader.session)
                action=result['actions'][name]
                selected=[entry for table in action.get('maps',[]) for entry in table['entries']
                          if 'control_address' in entry]
                unknown=sum('unreviewed_callback' in entry for entry in selected)
                action['capture_summary']={'selected_controls':len(selected),'unreviewed_callbacks':unknown,
                                           'dispatch_approved':False}
                print(name+': '+str(len(selected))+' controles; '+str(unknown)+' callbacks preservados para analise.',flush=True)
            except (OSError,ValueError,RuntimeError) as exc:
                result['actions'][name]={'error_type':type(exc).__name__,'error':str(exc)}
                print(name+': '+str(exc),flush=True)
        try:
            from aion.input_consumer_diagnostic import capture_controller_axis_consumers
            bindings=reader.bindings('Move_Forward')
            with reader.process(16777216) as process:
                result['controller_consumers']=capture_controller_axis_consumers(process,reader.roots,bindings)
            scan=result['controller_consumers']
            print('Controlador: '+str(scan['scanned'])+' blocos lidos; '+str(len(scan['candidates']))+' candidatos preservados.',flush=True)
        except (OSError,ValueError,RuntimeError) as exc:
            result['controller_consumers']={'error_type':type(exc).__name__,'error':str(exc)}
            print('Controlador: '+str(exc),flush=True)
    except (OSError,ValueError,RuntimeError) as exc:
        result['error_type']=type(exc).__name__;result['error']=str(exc)
        print('Leitura indisponivel: '+str(exc),flush=True)
    finally:
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
        print('Salvo em',out,flush=True)

if __name__=='__main__':main()
