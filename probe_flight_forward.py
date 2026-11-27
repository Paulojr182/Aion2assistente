"""Teste limitado do comando normal Move_Forward por um segundo; nao navega ate item."""
import ctypes
import json
import math
import time
from pathlib import Path
from probe_pathfind import find_pid
from probe_axis_pulse import find_window
from probe_flight_posture import wait_manual_flight
from aion.macro_reader import MacroReader
from aion.native_flight_forward import make_flight_forward_packet
from aion.background_probe import probe_thread

BASE=Path(__file__).resolve().parent

def main():
    print("TESTE SUSPENSO: personagem ficou parado na verificacao visual.")
    print("Repetir o delegate Move_Forward nao comprova W mantido. Nenhum comando enviado.")
    return

def _rejected_experiment():
    pid=find_pid();window=find_window(pid)
    reader=MacroReader(BASE,pid,window)
    artifact=reader.load('native/probe_build.json')['artifacts']['flight_forward']
    out=BASE/'native_analysis'/'flight_forward_test.json'
    out.parent.mkdir(parents=True,exist_ok=True)
    report={'scope':'bounded_normal_forward_test','hold_ms':1000,'samples':[]}
    try:
        print('Entre em voo MANUAL, aponte a camera para uma direcao livre e permane?a no jogo.',flush=True)
        wait_manual_flight(reader)
        bindings=reader.bindings('Move_Forward')
        def send(execute):
            packet=make_flight_forward_packet(bindings,reader.flight_state(),session=reader.session,
                                              hold_ms=1000,execute=execute)
            with reader.process() as process:
                return probe_thread(process,window,BASE/'native'/artifact['filename'],artifact['sha256'],
                                    packet=packet,protocol='flight_forward',completion_timeout=3)
        report['validation']=send(False)
        if not report['validation'].get('flight_forward_validated'):
            raise RuntimeError('Validacao do W normal recusada: '+str(report['validation']))
        print('Em 3 segundos: W normal mantido por 1 segundo e liberado automaticamente. Deixe o jogo em foco.',flush=True)
        time.sleep(3)
        user32=ctypes.WinDLL('user32',use_last_error=True)
        user32.GetForegroundWindow.restype=ctypes.c_void_p
        if user32.GetForegroundWindow()!=window:
            raise RuntimeError('Jogo nao esta em foco; nenhum comando de W enviado.')
        report['before']=reader.flight_state()
        report['reply']=send(True)
        if not report['reply'].get('flight_forward_completed'):
            raise RuntimeError('Comando normal nao terminou com liberacao confirmada: '+str(report['reply']))
        print('W liberado. Conferindo posicao e parada por 3 segundos.',flush=True)
        started=time.monotonic()
        while time.monotonic()-started<3:
            state=reader.flight_state()
            report['samples'].append({'t':round(time.monotonic()-started,3),'state':state})
            time.sleep(0.2)
        before=report['before']['position']['position']
        after=report['samples'][-1]['state']['position']['position']
        report['internal_root_displacement']=math.dist(before,after)
        report['visible_movement_verified']=False
        print('Variacao de coordenada interna (nao confirma movimento visual):',round(report['internal_root_displacement'],1))
        print('Informe se o voo foi continuo e com a postura normal; este teste ainda nao coleta.')
    except Exception as exc:
        report['error']=str(exc)
        raise
    finally:
        out.write_text(json.dumps(report,indent=1,default=str),encoding='utf-8')
        print('Salvo em',out)

if __name__=='__main__':main()
