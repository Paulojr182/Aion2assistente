"""Build the independent read-only probe and its owned hidden test host."""
import hashlib,json,subprocess
from pathlib import Path

base=Path(__file__).resolve().parent
compiler=base/'.tools/llvm-mingw-20261104-ucrt-x86_64/bin/clang++.exe'
archive=base/'.tools/llvm-mingw-20261104-ucrt-x86_64.zip'
expected='552191b5754c49a5a20723276a6fc56541ea1922c4c50b7b669022333fc1b40f'
if not compiler.is_file() or hashlib.file_digest(archive.open('rb'),'sha256').hexdigest()!=expected:
    raise RuntimeError('Compilador portátil ou arquivo verificado indisponível.')
artifacts={}
manifest_path=base/'native/probe_build.json'
previous=json.loads(manifest_path.read_text('utf8')).get('artifacts',{}) if manifest_path.exists() else {}
for stem,extension,flags in (('background_probe','.dll',['-shared']),('probe_test_host','.exe',[]),('lease_clock_test','.exe',[]),('macro_cycle','.dll',['-shared']),('movement_cycle','.dll',['-shared']),('flight_toggle','.dll',['-shared']),('flight_movement','.dll',['-shared']),('axis_pulse','.dll',['-shared']),('auto_move','.dll',['-shared']),('autorun_toggle','.dll',['-shared']),('flight_forward','.dll',['-shared'])):
    source=base/'native'/(stem+'.cpp');sources=[source]
    if stem=='macro_cycle':sources.extend((base/'native/background_probe.cpp',base/'native/internal_action_fingerprints.h',base/'native/lease_clock.h'))
    if stem=='lease_clock_test':sources.append(base/'native/lease_clock.h')
    if stem in ('movement_cycle','flight_movement'):sources.extend(base/'native'/name for name in ('macro_cycle.cpp','background_probe.cpp','internal_action_fingerprints.h','movement_fingerprints.h','lease_clock.h'))
    if stem=='auto_move':sources.extend(base/'native'/name for name in ('macro_cycle.cpp','background_probe.cpp','internal_action_fingerprints.h','lease_clock.h','auto_move_fingerprints.h','map_position_fingerprints.h'))
    if stem=='autorun_toggle':sources.extend(base/'native'/name for name in ('macro_cycle.cpp','background_probe.cpp','internal_action_fingerprints.h','lease_clock.h'))
    if stem in ('flight_toggle','axis_pulse','flight_forward'):sources.extend(base/'native'/name for name in ('macro_cycle.cpp','background_probe.cpp','internal_action_fingerprints.h','lease_clock.h'))
    source_hash=hashlib.sha256(b''.join(path.read_bytes() for path in sources)).hexdigest()
    output=source.with_name(stem+'_'+source_hash[:12]+extension)
    existing=previous.get(stem,{})
    if (existing.get('source_sha256')==source_hash and existing.get('filename')==output.name
            and output.is_file() and hashlib.sha256(output.read_bytes()).hexdigest()==existing.get('sha256')):
        artifacts[stem]=existing
        continue
    command=[str(compiler),'-std=c++17','-O2','-Wall','-Wextra','-Werror',
             '-Wl,--no-insert-timestamp','-Wl,--dynamicbase','-Wl,--nxcompat',*flags,str(source),'-o',str(output),'-luser32']
    subprocess.run(command,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
    artifacts[stem]={'filename':output.name,'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'source_sha256':source_hash,
                     'supports_controlled_game_calls':stem in ('macro_cycle','movement_cycle','flight_toggle','flight_movement','axis_pulse','auto_move','autorun_toggle','flight_forward')}
result={'schema':1,'scope':'independent_thread_probes_and_controlled_macro_cycle','toolchain_release':'https://github.com/mstorsjo/llvm-mingw/releases/tag/20261104',
        'toolchain_archive_sha256':expected,'artifacts':artifacts}
(base/'native/probe_build.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result))
