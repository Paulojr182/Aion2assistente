"""Extract reviewed NPC field data without executing original modules."""
import json
from pathlib import Path
base=Path(__file__).resolve().parent
source=Path(r'C:\Users\Paulinho7\Documents\KingAion2_AtaqueAutomatico\RecuperacaoHEXPYRION\constants_all\steam_host.retail_npc.json')
values=json.loads(source.read_text('utf-8'))
shapes=dict(values[251]['dictionary']);fields=dict(values[252]['dictionary'])
result={'name':'NpcDataTableItem','old_index':18116,'size':360,'alignment':8,'fields':[]}
for name,description in fields.items():
    offset,shape=description['items'];kind,number,type_id,cast_flags,name_number,count,stride=shapes[shape]['items']
    result['fields'].append({'name':name,'offset':offset,'kind':kind,'number':name_number,
                             'count':count,'stride':stride,'type_id':type_id,'cast_flags':cast_flags})
(base/'npc_schema.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print({'fields':len(result['fields'])})
