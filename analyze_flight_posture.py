"""Comparacao offline de postura; nao abre processos nem executa comandos de jogo."""
import json
import math
from collections import Counter
from pathlib import Path
BASE=Path(__file__).resolve().parent/'native_analysis'

def summarize(data):
    rows=[r for r in data['samples'] if r['movement_mode']==5]
    moving=[]
    for row in rows:
        value=row['cmc']['values'].get('MovementComponent.Velocity')
        if type(value) in (int,float) and math.isfinite(value) and value>50:
            moving.append(row)
    states=Counter(str(r['anim']['values'].get('AionCharAnimInstance.FlyMoveState')) for r in moving)
    return {'samples_in_flight':len(rows),'moving_samples':len(moving),
            'animation_states_while_moving':dict(states),
            'hover_state_while_moving_ratio':states.get('2',0)/len(moving) if moving else None}

def read_latest(label):
    index=json.loads((BASE/('flight_posture_'+label+'_latest.json')).read_text('utf-8'))
    name=index['file']
    if Path(name).name!=name or not name.endswith('.json'):
        raise ValueError('Nome de captura invalido.')
    return name,json.loads((BASE/name).read_text('utf-8'))

def main():
    report={'scope':'offline_comparison_no_game_actions','captures':{}}
    for label in ('manual','bot'):
        try:
            name,data=read_latest(label)
            report['captures'][label]={'file':name,**summarize(data)}
        except FileNotFoundError:
            report['captures'][label]={'stage':'capture_not_available'}
    report['limitation']='States describe correlation, not the cause. Never force animation fields from this report.'
    (BASE/'flight_posture_comparison.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True))

if __name__=='__main__':main()
