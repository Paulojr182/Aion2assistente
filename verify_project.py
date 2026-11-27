"""Verify shipped source/artifacts and owned tests; never opens the game."""
import ast,hashlib,json,sys,unittest
from datetime import datetime,timezone
from pathlib import Path


def main():
    base=Path(__file__).resolve().parent
    files=list(base.glob('*.py'))+list((base/'aion').glob('*.py'))+list((base/'tests').glob('*.py'))
    for path in files:ast.parse(path.read_text('utf-8-sig'),filename=str(path))
    manifest=json.loads((base/'native/probe_build.json').read_text('utf-8'))
    for name,artifact in manifest['artifacts'].items():
        source=[base/'native'/(name+'.cpp')]
        if name=='macro_cycle':source.extend(base/'native'/filename for filename in ('background_probe.cpp','internal_action_fingerprints.h','lease_clock.h'))
        if name in ('movement_cycle','flight_movement'):source.extend(base/'native'/filename for filename in ('macro_cycle.cpp','background_probe.cpp','internal_action_fingerprints.h','movement_fingerprints.h','lease_clock.h'))
        if name in ('flight_toggle','axis_pulse','autorun_toggle','flight_forward'):source.extend(base/'native'/filename for filename in ('macro_cycle.cpp','background_probe.cpp','internal_action_fingerprints.h','lease_clock.h'))
        if name=='auto_move':source.extend(base/'native'/filename for filename in ('macro_cycle.cpp','background_probe.cpp','internal_action_fingerprints.h','lease_clock.h','auto_move_fingerprints.h','map_position_fingerprints.h'))
        if name=='lease_clock_test':source.append(base/'native/lease_clock.h')
        if hashlib.sha256(b''.join(path.read_bytes() for path in source)).hexdigest()!=artifact['source_sha256']:
            raise RuntimeError('Artefato desatualizado em relação ao código: '+name)
        executable=base/'native'/artifact['filename']
        if hashlib.sha256(executable.read_bytes()).hexdigest()!=artifact['sha256']:
            raise RuntimeError('Hash do artefato não coincide: '+name)
    sys.path.insert(0,str(base/'tests'))
    suite=unittest.defaultTestLoader.discover(str(base/'tests'))
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    report={'scope':'local_owned_tests_not_live_game','finished_at':datetime.now(timezone.utc).isoformat(),
            'source_files_parsed':len(files),'tests_run':result.testsRun,'failures':len(result.failures),
            'errors':len(result.errors),'ok':result.wasSuccessful(),
            'native_manifest_sha256':hashlib.sha256((base/'native/probe_build.json').read_bytes()).hexdigest()}
    folder=base/'native_analysis';folder.mkdir(exist_ok=True)
    (folder/'verification_local.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report))
    return 0 if report['ok'] else 1


if __name__=='__main__':raise SystemExit(main())
