"""A-tune repeat-delivery concentration analysis using existing predictions."""
import argparse, json
from collections import Counter, defaultdict
from pathlib import Path
from validation.alerts import AlertConfig, workload

CONFIGS = [(0.10, 2, 6), (0.15, 1, 6), (0.05, 2, 12), (0.05, 1, 18)]

def analyze(predictions, config):
    t, p, c = config
    rows = sorted(predictions, key=lambda r: (r['site'], r['record_id'], r['hour']))
    result = workload(rows, AlertConfig(threshold=t, persistence=p, cooldown_hours=c))
    deliveries = defaultdict(list)
    for event in result['trace']:
        if event['delivered']:
            deliveries[(event['site'], event['record_id'])].append(event['hour'])
    counts = Counter(len(v) for v in deliveries.values())
    total = sum(len(v) for v in deliveries.values())
    repeats = total - len(deliveries)
    ordered = sorted((len(v) for v in deliveries.values()), reverse=True)
    top = []
    for n in (1, 3, 5):
        top.append({'top_records': n, 'deliveries': sum(ordered[:n]), 'repeat_deliveries': max(0, sum(ordered[:n])-min(n,len(ordered))), 'share_total_deliveries_percent': 100*sum(ordered[:n])/total if total else 0})
    gaps = [b-a for hs in deliveries.values() for a,b in zip(hs, hs[1:])]
    dist = {str(k) if k < 5 else '5+': sum(v for n,v in counts.items() if (n==k if k<5 else n>=5)) for k in range(1,6)}
    return {'threshold':t,'persistence':p,'cooldown_hours':c,'delivered_alerts':total,'unique_records':len(deliveries),'repeat_deliveries':repeats,'repeat_percentage':100*repeats/total if total else 0,'distribution':dist,'top_concentration':top,'inter_alert_gap_hours':{'count':len(gaps),'min':min(gaps) if gaps else None,'median':sorted(gaps)[len(gaps)//2] if gaps else None,'max':max(gaps) if gaps else None}}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--predictions',type=Path,required=True); ap.add_argument('--out',type=Path,required=True); a=ap.parse_args()
    p=json.loads(a.predictions.read_text(encoding='utf-8'))['predictions']; out={'split':'A tune','configurations':[analyze(p,c) for c in CONFIGS]}
    a.out.parent.mkdir(parents=True,exist_ok=True); a.out.write_text(json.dumps(out,indent=2),encoding='utf-8'); print(json.dumps(out,indent=2))
if __name__=='__main__': main()
