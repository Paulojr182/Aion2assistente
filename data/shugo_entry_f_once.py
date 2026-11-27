import ctypes as c,json,sys
from pathlib import Path
from ctypes.wintypes import DWORD
base=Path(__file__).resolve().parents[1];sys.path.insert(0,str(base))
from aion.macro_reader import MacroReader
from aion.macro_transport import MacroTransport
from aion.quest_tracker import capture_quest_tracker
u=c.windll.user32;h=u.FindWindowW(None,'AION2  ')
pid=DWORD();u.GetWindowThreadProcessId(h,c.byref(pid))
result={}
try:
 r=MacroReader(base,pid.value,h)
 t=MacroTransport(r)
 frame,_=capture_quest_tracker(h,full_window=True)
 if frame.size!=(1920,1080):raise RuntimeError('Unexpected layout')
 box=(1590,1005,1630,1030) if len(sys.argv)==1 else (1020,580,1060,620)
 colors=frame.crop(box).getdata()
 if sum(red>175 and green>105 and blue*2<red for red,green,blue in colors)<180:
  raise RuntimeError('Expected gold button not found at the verified location')
 result={'sent':t.collect(t.snapshot()),'telemetry':t.telemetry()}
 t.close()
except Exception as exc:result={'error':str(exc)}
Path(__file__).with_suffix('.json').write_text(json.dumps(result),encoding='utf-8')
