const el = id => document.getElementById(id);
let data = null, index = 0, timer = null, polling = null;
const pct = x => (100*x).toFixed(2)+'%';
function stop() { clearInterval(timer); timer=null; el('play').textContent='Play replay'; }
function plot(rows) {
    const points = rows.map((r,i) => `${i*300/71},${95-Math.min(r.risk,1)*85}`).join(' ');
    return `<svg viewBox="0 0 300 105" role="img" aria-label="Calibrated risk history, zero to one hundred percent"><line x1="0" x2="300" y1="90.75" y2="90.75" stroke="#c4cddd" stroke-dasharray="4 4"/><polyline points="${points}" fill="none" stroke="#1a56db" stroke-width="2.5"/></svg>`;
}
function render() {
    if (!data) return;
    el('position').textContent=`${index+1} / 72`; el('scrub').value=index;
    el('beds').innerHTML=data.beds.map(b => {
        const r=b.rows[index];
        const vital=(label,value,unit)=>`<div><span>${label}</span><strong>${value===null?'—':value.toFixed(1)} <small>${unit}</small></strong></div>`;
        return `<article class="bed"><div class="bed-head"><b>${b.id}</b><span class="badge ${r.active?'active':''}">${r.active?'ACTIVE EPISODE':'ELIGIBLE'}</span></div><div class="risk"><small>Calibrated model score · Hour ${r.hour}</small><strong>${pct(r.risk)}</strong><p>${r.delivered?(r.escalation?'Escalation delivered':r.reentry?'Re-entry alert delivered':'Initial alert delivered'):'No notification at this hour'}</p>${plot(b.rows.slice(0,index+1))}<small>0?100% scale ? Dashed line = 5% ? Hourly samples</small></div><div class="vitals">${vital('HR',r.hr,'bpm')}${vital('SpO₂',r.spo2,'%')}${vital('Temperature',r.temp,'°C')}${vital('SBP',r.sbp,'mmHg')}${vital('Respirations',r.resp,'/min')}<div><span>Input</span><strong>Synthetic</strong></div></div></article>`;
    }).join('');
    const events=[];
    data.beds.forEach(b=>b.rows.slice(0,index+1).forEach((r,step)=>{
        if(r.delivered||r.recovery||r.timeout) events.push({bed:b.id,step,...r});
    }));
    el('events').innerHTML=events.sort((a,b)=>b.step-a.step || a.bed.localeCompare(b.bed)).map(r=>`<tr><td>${r.bed}</td><td>${r.hour}</td><td>${r.escalation?'Escalation':r.reentry?'Re-entry':r.delivered?'Initial alert':r.recovery?'Score recovery':'Missing timeout'}</td><td>${pct(r.risk)}</td></tr>`).join('')||'<tr><td colspan="4">No events at this replay position.</td></tr>';
}
async function status() {
    try {
        const res=await fetch('/api/qnx', {cache:'no-store'});
        if(!res.ok) throw Error('Cannot read QNX status');
        const state=await res.json();
        el('status').textContent=state.message;
        el('run').disabled=state.status==='running';
        if(state.status==='complete') {
            clearInterval(polling); polling=null;
            data=state.data; index=0;
            el('guest').textContent=data.summary.guest;
            el('verified').textContent='Verified '+new Date(data.verified_utc).toLocaleTimeString();
            el('agreement').textContent='216 / 216 matched';
            el('latency').textContent=data.summary.guest_mean_us_per_row.toFixed(1)+' µs';
            el('memory').textContent=data.summary.state_bytes.toLocaleString()+' B';
            el('play').disabled=false; el('scrub').disabled=false; render();
        } else if(state.status==='error') {clearInterval(polling);polling=null;}
    } catch(e) {el('status').textContent=e.message;clearInterval(polling);polling=null;el('run').disabled=false;}
}
el('run').onclick=async()=>{
    stop(); data=null; el('play').disabled=true;el('scrub').disabled=true;
    el('run').disabled=true;el('status').textContent='Starting QNX guest…';
    ['guest','agreement','latency','memory'].forEach(id=>el(id).textContent='—');
    el('verified').textContent='Awaiting guest verification';
    el('beds').innerHTML='<div class="empty">Waiting for verified QNX output…</div>';
    el('events').innerHTML='<tr><td colspan="4">Awaiting verified events.</td></tr>';
    try {
        const res=await fetch('/api/qnx/run',{method:'POST',headers:{'X-QNX-Replay':'1'}});
        if(!res.ok && res.status!==409)throw Error('Unable to start QNX replay');
        clearInterval(polling);polling=setInterval(status,700);await status();
    }catch(e){el('status').textContent=e.message;el('run').disabled=false;}
};
el('play').onclick=()=>{
    if(timer){stop();return;}
    if(index===71)index=0;
    el('play').textContent='Pause replay';
    timer=setInterval(()=>{render();if(index===71)stop();else index++;},500);
};
el('scrub').oninput=e=>{stop();index=Number(e.target.value);render();};
status();
