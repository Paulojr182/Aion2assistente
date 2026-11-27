"""Build the owned movement component with a verified portable toolchain."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolchain',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    base=Path(__file__).resolve().parent
    archive=args.toolchain.parent/'llvm-mingw-20261104-ucrt-x86_64.zip'
    expected='552191b5754c49a5a20723276a6fc56541ea1922c4c50b7b669022333fc1b40f'
    if hashlib.file_digest(archive.open('rb'),'sha256').hexdigest()!=expected:
        raise ValueError('Toolchain archive digest differs')
    names=('movement_cycle.cpp','macro_cycle.cpp','background_probe.cpp',
           'internal_action_fingerprints.h','movement_fingerprints.h','lease_clock.h')
    source_hash=hashlib.sha256(b''.join((base/'native'/name).read_bytes() for name in names)).hexdigest()
    args.output_dir.mkdir(parents=True,exist_ok=True)
    output=args.output_dir/('movement_cycle_'+source_hash[:12]+'.dll')
    command=[str(args.toolchain/'bin/clang++.exe'),'-std=c++17','-O2','-Wall','-Wextra','-Werror',
             '-shared','-Wl,--no-insert-timestamp','-Wl,--dynamicbase','-Wl,--nxcompat',
             str(base/'native/movement_cycle.cpp'),'-o',str(output),'-luser32']
    subprocess.run(command,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
    report={'schema':1,'scope':'owned_bounded_game_thread_movement',
            'toolchain_archive_sha256':expected,'filename':str(output.resolve()),
            'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
            'source_sha256':source_hash,'sources':list(names)}
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
