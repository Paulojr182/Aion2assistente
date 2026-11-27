import ctypes as c, json, time
from ctypes.wintypes import HWND,POINT,RECT
from pathlib import Path
u=c.windll.user32
u.FindWindowW.restype=u.GetForegroundWindow.restype=HWND
u.SetForegroundWindow.argtypes=[HWND]
h=u.FindWindowW(None,'AION2  ')
old=u.GetForegroundWindow();orig=POINT();u.GetCursorPos(c.byref(orig))
r=RECT();result={}
if h and u.GetClientRect(h,c.byref(r)) and (r.right,r.bottom)==(1920,1080):
    if old!=h:u.SetForegroundWindow(h)
    time.sleep(.2)
    if u.GetForegroundWindow()==h:
        point=POINT(1040,390);u.ClientToScreen(h,c.byref(point))
        u.keybd_event(0xA4,0x38,8,0)
        try:
            time.sleep(.25)
            u.SetCursorPos(point.x,point.y)
            u.mouse_event(1,1,0,0,0)
            time.sleep(.25)
            u.mouse_event(2,0,0,0,0)
            try:time.sleep(.16)
            finally:u.mouse_event(4,0,0,0,0)
            result['sent']=True
            time.sleep(.4)
        finally:
            u.keybd_event(0xA4,0x38,10,0)
            u.SetCursorPos(orig.x,orig.y)
            if old and old!=h:u.SetForegroundWindow(old)
result['focus_restored']=u.GetForegroundWindow()==old
Path(__file__).with_suffix('.json').write_text(json.dumps(result),encoding='utf-8')
