"""Verify hook delivery against an owned hidden test process, never the game."""
import hashlib,json,subprocess
from pathlib import Path
from types import SimpleNamespace
from aion.background_probe import probe_thread

base=Path(__file__).resolve().parent
manifest=json.loads((base/'native/probe_build.json').read_text('utf-8'))['artifacts']
host=base/'native'/manifest['probe_test_host']['filename'];dll=base/'native'/manifest['background_probe']['filename']
if hashlib.sha256(host.read_bytes()).hexdigest()!=manifest['probe_test_host']['sha256']:
    raise RuntimeError('Host de teste não corresponde ao artefato compilado.')
child=subprocess.Popen([str(host)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='ascii',
                       creationflags=subprocess.CREATE_NO_WINDOW)
try:
    line=child.stdout.readline().strip();parts=line.split()
    if len(parts)!=6:raise RuntimeError('Host de teste não retornou uma janela válida: '+line)
    pid,tid,window,birth,module_base,image_size=map(int,parts)
    if pid!=child.pid:raise RuntimeError('PID do host de teste não corresponde ao filho criado.')
    # The owned host supplies its lifecycle metadata; the DLL independently
    # verifies all of it. This does not relax the AION2 header checks.
    process=SimpleNamespace(pid=pid,session=f'{pid}:{birth}:{module_base:x}',base=module_base,image_size=image_size)
    result=probe_thread(process,window,dll,manifest['background_probe']['sha256'])
    if not result['game_thread_roundtrip_verified'] or result['observed_tid']!=tid:
        raise RuntimeError('O roundtrip do host de teste não foi validado.')
    wrong_birth=SimpleNamespace(pid=pid,session=f'{pid}:{birth+1}:{module_base:x}',base=module_base,image_size=image_size)
    rejected=probe_thread(wrong_birth,window,dll,manifest['background_probe']['sha256'])
    if rejected['probe_result']!=5 or rejected['game_thread_roundtrip_verified']:
        raise RuntimeError('O probe aceitou uma identidade de processo inválida.')
    result['wrong_birth_rejected']=True
    result['target_scope']='owned_hidden_test_host_not_AION2'
    (base/'native_analysis/background_probe_selftest.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result))
finally:
    if child.poll() is None:child.terminate()
    child.wait(timeout=5)
