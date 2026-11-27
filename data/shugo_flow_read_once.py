import ctypes,json,sys,time
from ctypes.wintypes import DWORD
from pathlib import Path
base=Path(__file__).resolve().parents[1];sys.path.insert(0,str(base))
from aion.macro_reader import MacroReader
from aion.native_player import observe_player,ObjectRegistry
from aion.reflection_fields import ReflectionSchema
from aion.dialog_map import read_dialog_map
from aion.target_code import widget_visibility
u=ctypes.windll.user32;h=u.FindWindowW(None,'AION2  ')
pid=DWORD();u.GetWindowThreadProcessId(h,ctypes.byref(pid))
out=Path(__file__).with_suffix('.jsonl')
def write(payload):
    with out.open('a',encoding='utf-8') as f:
        f.write(json.dumps({'time':time.strftime('%H:%M:%S'),**payload},ensure_ascii=False)+'\n')
try:
    r=MacroReader(base,pid.value,h)
    deadline=time.monotonic()+390
    previous=None
    while time.monotonic()<deadline:
        try:
            with r.process(16777216) as p:
                pl=observe_player(p,r.roots)
                reg=ObjectRegistry(p,r.roots)
                reg.allow_widgets(pl['roles']['player']['class_address'])
                s=ReflectionSchema(reg,max_bytes=1048576)
                game=reg.object(pl['roles']['game_instance']['address'])
                ui=s.linked(game,'AionGameInstance','UISystem')
                f=s.field(ui,'AionUISystem','LoadedDialogMap')
                if (f.kind,f.count,f.stride)!=('MapProperty',1,80):
                    raise ValueError('Dialog layout changed')
                visible=[]
                for key,addr in read_dialog_map(p.read,ui['address']+f.offset):
                    if not addr:continue
                    try:
                        name=s.name(key[:8])[0]
                        dialog=reg.object(addr)
                        root=s.linked(dialog,'AionDialog','RootWidget')
                        if root and widget_visibility(s,root,r.visibility,r.target_definitions)['locally_visible']:
                            visible.append((name,root['class_name']))
                    except (ValueError,RuntimeError,OSError):
                        continue
                s.verify();reg.verify()
            snap=r.snapshot()
            target=snap.target
            current={'visible':sorted(visible), 'attackable_target':bool(target and target.eligible and target.health>0)}
        except (ValueError,RuntimeError,OSError) as exc:
            current={'error':str(exc)}
        if current!=previous:
            write(current);previous=current
        time.sleep(.35)
    write({'finished':True})
except Exception as e:
    write({'error':f'{type(e).__name__}: {e}'})
