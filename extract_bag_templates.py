"""Extract original bag-capacity/accessor instruction patterns as data."""
import json
from extract_interaction_templates import BASE,make_templates


def main():
    profile=json.loads((BASE/'native_analysis/reference_runtime_profile.json').read_text('utf-8'))
    records=make_templates(profile,tuple(('controls',name) for name in (
        'bag_capacity','bag_config_accessor','bag_table_accessor')))
    (BASE/'bag_code_templates.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
    print(json.dumps({'templates':len(records),'bytes':sum(len(bytes.fromhex(r['expected'])) for r in records)}))


if __name__=='__main__':main()
