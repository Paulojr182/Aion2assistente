"""Leitura passiva de raiz e malha; nao envia movimento ou entradas."""
import json
import time
from pathlib import Path
from probe_pathfind import find_pid
from probe_flight_posture import describe,capture
from aion.macro_reader import MacroReader
from aion.native_player import RegistryChanged
from aion.reflection_fields import ReflectionChanged
BASE=Path(__file__).resolve().parent

def main():
    reader=MacroReader(BASE,find_pid(),None)
    objects,fields=describe(reader)
    result={'scope':'passive_root_mesh_comparison','session':reader.session,'samples':[],'errors':[]}
    out=BASE/'native_analysis'/'position_consistency.json'
    print('SOMENTE LEITURA: fique parado por 5 segundos. Nao execute teste de W/coleta junto.',flush=True)
    start=time.monotonic()
    try:
        while time.monotonic()-start<5:
            try:
                row=capture(reader,objects,fields);row['t']=round(time.monotonic()-start,3)
                result['samples'].append(row)
            except (RegistryChanged,ReflectionChanged) as exc:
                result['errors'].append(type(exc).__name__)
            time.sleep(0.2)
    finally:
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(result,indent=1,default=str),encoding='utf-8')
        print('Final:',len(result['samples']),'amostras. Salvo em',out)

if __name__=='__main__':main()
