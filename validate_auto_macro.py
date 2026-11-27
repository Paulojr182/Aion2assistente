"""Bounded live check through the same closed API used by the desktop panel."""
import argparse,json,time,uuid
from datetime import datetime,timezone
from pathlib import Path
from aion.combat_protocol import request


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pipe-name',required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--seconds',type=int,default=90)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    if not 10<=args.seconds<=180:parser.error('Prazo permitido: 10 a 180 segundos.')
    report={'run_id':uuid.uuid4().hex,'started_at':datetime.now(timezone.utc).isoformat(),
            'scope':'live_closed_combat_api','execution_requested':args.execute,'ok':False,'samples':[]}
    started=False
    try:
        deadline=time.monotonic()+45
        while True:
            try:status=request(args.pipe_name,'status')
            except FileNotFoundError:
                if time.monotonic()>=deadline:raise
                time.sleep(0.2);continue
            if status['state']=='error':raise RuntimeError(status.get('detail',status['message']))
            if status.get('connected'):break
            if time.monotonic()>=deadline:raise TimeoutError('O cliente não terminou a validação.')
            time.sleep(0.2)
        if not args.execute:
            report.update(ok=True,preflight=status)
        else:
            if status.get('running'):
                request(args.pipe_name,'stop');deadline=time.monotonic()+6
                while True:
                    status=request(args.pipe_name,'status')
                    if status.get('state')=='stopped' and not status.get('running'):break
                    if time.monotonic()>=deadline:raise TimeoutError('A rotina anterior não encerrou para o teste.')
                    time.sleep(0.1)
            baseline=status.get('defeated_total',0);damage_baseline=status.get('damage_events',0)
            telemetry_baseline=status.get('telemetry',{})
            request(args.pipe_name,'start');started=True
            start=time.monotonic();deadline=start+args.seconds
            while time.monotonic()<deadline:
                status=request(args.pipe_name,'status')
                report['samples'].append({'elapsed':round(time.monotonic()-start,3),**status})
                if status['state']=='error':raise RuntimeError(status.get('detail',status['message']))
                if status.get('player_health',1)<=0:raise RuntimeError('O personagem morreu durante o teste.')
                if (status.get('defeated_total',0)-baseline>=2 and status.get('telemetry',{}).get('collect_commands',0)-telemetry_baseline.get('collect_commands',0)>=2):break
                time.sleep(0.25)
            stats=status.get('telemetry',{})
            delta={key:stats.get(key,0)-telemetry_baseline.get(key,0)
                   for key in ('macro_starts','renewals','background_samples','foreground_samples','target_commands','collect_commands','background_collect_commands')}
            report.update(defeats=status.get('defeated_total',0)-baseline,
                          damage_events=status.get('damage_events',0)-damage_baseline,
                          native_telemetry=delta,defeated_targets=status.get('defeated_targets',[]))
            report['flow_verified']=(report['defeats']>=2 and report['damage_events']>=2
                and delta['background_collect_commands']>=2 and delta['macro_starts']>=2 and delta['renewals']>=3
                and delta['background_samples']>=3 and delta['foreground_samples']==0)
    except Exception as exc:
        report.update(error_type=type(exc).__name__,error=str(exc))
    finally:
        if started:
            try:
                request(args.pipe_name,'stop');deadline=time.monotonic()+6
                while True:
                    status=request(args.pipe_name,'status')
                    if not status.get('running') and status.get('state')=='stopped' and status.get('macro_active') is False:
                        report['stop_confirmed']=True;break
                    if time.monotonic()>=deadline:raise TimeoutError('Parada não confirmada no prazo.')
                    time.sleep(0.1)
            except Exception as exc:report.update(stop_confirmed=False,stop_error=str(exc))
        if args.execute:report['ok']=bool(report.get('flow_verified') and report.get('stop_confirmed') and 'error' not in report)
        report['finished_at']=datetime.now(timezone.utc).isoformat()
        args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({key:value for key,value in report.items() if key!='samples'},ensure_ascii=True))
    return 0 if report['ok'] else 1


if __name__=='__main__':raise SystemExit(main())
