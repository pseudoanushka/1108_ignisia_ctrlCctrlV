"""Execute the preregistered 12-variant v02 A-tune sweep once."""
import csv, hashlib, json
from collections import defaultdict
from pathlib import Path
from validation.escalation_v02 import Config
from validation.utility import normalized_utility

SOURCE=Path('.local_data/streaming_tune_evaluation_20261212.json')
OUT=Path('docs/analysis/v02_final_sweep_a_tune_v01.json')

class SweepState:
    def __init__(self,c,global_gate,relapse):
        self.c,self.global_gate,self.relapse=c,global_gate,relapse
        self.active=False; self.high=self.low=self.missing=0
        self.hour=self.prev=self.peak=self.nadir=self.last=None
        self.ever_alerted=False
    def step(self,h,p):
        c=self.c; valid=p is not None
        self.missing=0 if valid else self.missing+1
        if valid:
            self.high=self.high+1 if p>=c.high else 0
            self.low=self.low+1 if p<c.alpha*c.high else 0
        elif self.missing>c.max_gap: self.high=self.low=0
        rec=self.active and valid and self.low>=c.low_bins
        timeout=self.active and self.missing>=c.timeout
        if rec or timeout:
            self.active=False; self.peak=self.nadir=None
            if not self.global_gate: self.last=None
        was=self.active
        qualified=valid and self.high>=c.high_bins
        cooling=self.last is not None and h-self.last<c.cooldown
        peak_jump=valid and self.peak is not None and p-self.peak>=c.delta
        relapse_jump=(self.relapse and valid and self.nadir is not None and self.nadir<c.high and p-self.nadir>=c.delta)
        esc=bool(was and qualified and self.prev is not None and p>self.prev and (peak_jump or relapse_jump))
        post=bool(qualified and not was and self.ever_alerted)
        onset=bool(qualified and not was)
        onset_deliver=onset and not (self.global_gate and cooling)
        delivered=bool(onset_deliver or esc)
        if was and valid:
            self.peak=max(self.peak,p); self.nadir=min(self.nadir,p)
        if delivered:
            if not was:self.peak=p
            self.nadir=p; self.last=h; self.active=True; self.ever_alerted=True
        self.hour,self.prev=h,p
        return {'delivered':delivered,'active':self.active,'post_recovery_onset_alert':post and onset_deliver,
                'onset_suppressed':post and not onset_deliver,'escalation':esc,'recovery':bool(rec),'timeout':bool(timeout)}
    def update(self,h,p):
        if self.hour is not None:
            for x in range(self.hour+1,h):self.step(x,None)
        return self.step(h,p)

def metrics(groups,alpha,gate,relapse):
    c=Config(high=.05,alpha=alpha,delta=.05,high_bins=2,low_bins=2,max_gap=0,timeout=6,cooldown=6,relapse=relapse)
    dscore=[]; ascore=[]; alerts=post=esc=records=rec=to=0; alerted=set()
    for key,rows in sorted(groups.items()):
        s=SweepState(c,gate,relapse); ev=[s.update(r['hour'],r['probability']) for r in rows]
        y=[r['label'] for r in rows]; d=[int(x['delivered']) for x in ev]; a=[int(x['active']) for x in ev]
        dscore.append((y,d));ascore.append((y,a));n=sum(d);alerts+=n;records+=bool(n)
        if n:alerted.add(key)
        post+=sum(x['post_recovery_onset_alert'] and x['delivered'] for x in ev)
        esc+=sum(x['escalation'] and x['delivered'] for x in ev)
        rec+=sum(x['recovery'] for x in ev);to+=sum(x['timeout'] for x in ev)
    ud,ua=normalized_utility(dscore),normalized_utility(ascore)
    return {'alpha':alpha,'cooldown_mode':'global_reentry_gate' if gate else 'episode_only','escalation_mode':'peak_or_relapse' if relapse else 'peak_exceedance','delivered_utility':ud['normalized_utility'],'active_state_utility':ua['normalized_utility'],'alerts':alerts,'unique_records_alerted':int(records),'post_recovery_onset_alerts':post,'in_episode_escalation_alerts':esc,'repeat_alerts':post+esc,'repeat_rate_percent':100*(post+esc)/alerts if alerts else 0,'score_recoveries':rec,'timeout_resets':to,'eta':ua['normalized_utility']/alerts if alerts else None,'_alerted':alerted}

def main():
    if OUT.exists() or OUT.with_suffix('.csv').exists():raise ValueError('Refusing to overwrite sweep outputs')
    raw=SOURCE.read_bytes(); source=json.loads(raw)
    if source.get('split')!='tune':raise ValueError('Tune input required')
    groups=defaultdict(list)
    for r in source['predictions']:
        if r['site']!='A':raise ValueError('A-only input required')
        groups[r['record_id']].append(r)
    for rows in groups.values():
        rows.sort(key=lambda r:r['hour'])
        if any(b['hour']-a['hour']!=1 for a,b in zip(rows,rows[1:])):raise ValueError('Duplicate or missing grid row')
    result=[]
    for alpha in (.60,.70,.80):
      for gate in (False,True):
       for relapse in (False,True):result.append(metrics(groups,alpha,gate,relapse))
    # Matching no-gate policy is the recall reference for same alpha and relapse.
    lookup={(x['alpha'],x['escalation_mode']):x for x in result if x['cooldown_mode']=='episode_only'}
    for x in result:
        ref=lookup[(x['alpha'],x['escalation_mode'])]
        x['recall_vs_matching_no_gate_percent']=100*len(x['_alerted'] & ref['_alerted'])/len(ref['_alerted']) if ref['_alerted'] else 100.
        x['eligible']=x['recall_vs_matching_no_gate_percent']==100. and x['repeat_rate_percent']<=25.
    eligible=[x for x in result if x['eligible']]
    # Deterministic hierarchy: eta desc; active-state utility desc; alerts asc;
    # alpha asc; episode-only before global gate; peak-only before relapse.
    rank=lambda x:(-x['eta'],-x['active_state_utility'],x['alerts'],x['alpha'],0 if x['cooldown_mode']=='episode_only' else 1,0 if x['escalation_mode']=='peak_exceedance' else 1)
    selected=sorted(eligible,key=rank)[0] if eligible else None
    frozen=None if selected is None else {k:selected[k] for k in ('alpha','cooldown_mode','escalation_mode')}
    for x in result:
        del x['_alerted']
    report={'protocol':'docs/analysis/v02_preregistered_final_sweep.md','source_sha256':hashlib.sha256(raw).hexdigest(),'source_model_sha256':source.get('model_sha256'),'split':'A tune','records':len(groups),'opportunities':len(source['predictions']),'grid':{'alpha':[.60,.70,.80],'cooldown_modes':['episode_only','global_reentry_gate'],'escalation_modes':['peak_exceedance','peak_or_relapse']},'selection_rule':'100% unique-record recall vs matching no-gate comparator and repeat rate <=25%; maximize eta, then active-state utility, then minimize alerts, alpha ascending, episode-only, peak-only.','tie_break_order':['eta descending','active_state_utility descending','alerts ascending','alpha ascending','episode_only before global_reentry_gate','peak_exceedance before peak_or_relapse'],'eligible_count':len(eligible),'selected_configuration':frozen,'results':result}
    OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    with OUT.with_suffix('.csv').open('w',newline='',encoding='utf-8') as f:
        fields=[k for k in result[0]];w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(result)
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
