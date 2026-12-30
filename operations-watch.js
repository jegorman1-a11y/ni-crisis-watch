(() => {
  'use strict';
  const $=id=>document.getElementById(id), regions={ni:'Northern Ireland',roi:'Republic of Ireland',london:'London'}, cats={fatal:'Fatal incident reports',serious:'Serious incident reports',emergency:'Major emergency reports'}, services={weather:'Weather warnings',flood:'Flood warnings',power:'Electricity',water:'Water',roads:'Roads',rail:'Rail',ferry:'Ferries'};
  if(!$('operations-watch')||!$('incident-trends'))return;
  const el=(tag,cls,txt)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(txt!==undefined)x.textContent=txt;return x;};
  const safeLink=(url,label)=>{let u;try{u=new URL(url);if(u.protocol!=='https:'||u.username||u.password)throw Error();}catch{return el('span','',label);};const a=el('a','',label+' ↗');a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';return a;};
  const fmt=v=>{const d=new Date(v);return Number.isFinite(d.getTime())?d.toLocaleString('en-GB',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',timeZone:'Europe/London'})+' UK/Ireland':'Not checked';};
  const signal=(level,label)=>{const n=el('span','ops-signal',label);n.dataset.level=level;return n;};
  const stale=v=>{const t=Date.parse(v);return !Number.isFinite(t)||Date.now()-t>6*3600000||t>Date.now()+600000;};
  let lastData=null,failed=false,period=7;
  function renderOperations(){
    const regBox=$('ops-regions'),serviceBox=$('ops-services'),ops=lastData?.operations;
    regBox.replaceChildren();serviceBox.replaceChildren();
    const outdated=failed||stale(ops?.generated_at);$('ops-updated').textContent=!ops?'Awaiting first published operations collection':outdated?'Saved / stale · '+fmt(ops.generated_at):'Collected '+fmt(ops.generated_at);
    for(const [key,name] of Object.entries(regions)){
      const r=ops?.regions?.[key], sources=Array.isArray(r?.sources)?r.sources:[], warnings=sources.filter(s=>s.category==='weather'||s.category==='flood');
      const card=el('article','ops-region');card.append(el('h3','',name));
      const levels={red:'Red warning reported',amber:'Warning / disruption reported',green:'No alerts in checked feeds',unknown:'Coverage unavailable'};
      const level=outdated||!Object.hasOwn(levels,r?.status)?'unknown':r.status;
      card.append(signal(level,levels[level]));card.append(el('p','',outdated?'Latest automated checks unavailable or stale. See original sources.':r?.summary||'Waiting for monitored official sources.'));
      for(const s of warnings){
        const w=el('div','ops-warning');w.append(safeLink(s.url,s.name));
        if(s.status!=='ok'||outdated){w.append(document.createTextNode(s.status==='manual'?' · Check directly':' · Not current'));}
        else if(!s.items?.length){w.append(document.createTextNode(' · No active warnings returned'));}
        else{for(const x of s.items){const line=el('div','',`${x.level?x.level[0].toUpperCase()+x.level.slice(1):x.severity==='red'?'Red':x.severity==='amber'?'Warning':'Advisory'} · `);line.append(safeLink(x.url||s.url,x.title));w.append(line);}}
        if(s.scope)w.append(el('small','ops-warning-scope',s.scope));if(s.note)w.append(el('small','ops-warning-scope',s.note));if(s.checked_at&&s.status!=='manual')w.append(el('small','ops-warning-scope',`Checked ${fmt(s.checked_at)}`));card.append(w);
      }
      regBox.append(card);
      const panel=el('article','ops-service-region');panel.append(el('h4','',name));
      const infra=sources.filter(s=>s.category!=='weather'&&s.category!=='flood');
      if(!infra.length)panel.append(el('p','ops-muted','Awaiting published service links.'));
      for(const s of infra){
        const row=el('div','ops-service'),head=el('div','ops-service-heading');head.append(el('strong','',services[s.category]||s.category));
        const items=Array.isArray(s.items)?s.items:[], verified=s.status==='ok'&&!outdated;
        const tone=!verified?'unknown':items.some(x=>x.severity==='red')?'red':items.length?'amber':'green';
        const label=s.status==='manual'?'Check directly':!verified?'Unavailable / stale':items.length?'Notice reported':'None returned';
        head.append(signal(tone,label));row.append(head,safeLink(s.url,s.name));
        if(s.scope)row.append(el('small','',s.scope));if(s.note)row.append(el('p','',s.note));
        if(verified){for(const x of items){const line=el('p','');line.append(safeLink(x.url||s.url,x.title));row.append(line);}}
        if(s.checked_at&&s.status!=='manual')row.append(el('small','',`Checked ${fmt(s.checked_at)}`));panel.append(row);
      }
      serviceBox.append(panel);
    }
  }
  function renderTrends(){
    const trends=lastData?.incident_trends, days=(Array.isArray(trends?.days)?trends.days:[]).slice(-period), totals=$('ops-trend-totals'), chart=$('ops-trend-regions'), categories=$('ops-trend-categories');totals.replaceChildren();chart.replaceChildren();categories.replaceChildren();
    if(!days.length){$('ops-trend-coverage').textContent='Waiting for first history collection. Earlier unobserved days will remain unknown.';return;}
    const count=values=>values.filter(Number.isFinite).reduce((sum,v)=>sum+v,0);
    const coverageDays=days.filter(d=>d.coverage==='covered').length,partialDays=days.filter(d=>d.coverage==='partial').length;
    $('ops-trend-coverage').textContent=`${coverageDays}/${days.length} fully monitored days · ${partialDays} partial · ${days.length-coverageDays-partialDays} uncollected${failed||stale(trends.generated_at)?' · Saved history; collection may be stale':''}.`;
    for(const [key,name] of Object.entries(regions)){
      const vals=days.map(d=>d.regions?.[key]?.count), n=vals.some(Number.isFinite)?count(vals):null;const card=el('div','ops-trend-card');card.append(el('small','',name),el('b','',n===null?'—':String(n)),el('small','',n===null?'Not collected':'Observed reports · '+period+' days'));totals.append(card);
    }
    const max=Math.max(1,...days.flatMap(d=>Object.keys(regions).map(k=>d.regions?.[k]?.count||0)));
    const grid=el('div','ops-chart-grid');grid.style.setProperty('--dates',days.length);grid.setAttribute('role','group');grid.setAttribute('aria-label','Daily observed report counts by region; dates are UTC');
    for(const [key,name] of Object.entries(regions)){
      grid.append(el('div','ops-chart-label',name));
      for(const d of days){const r=d.regions?.[key],v=r?.count,cell=el('div','ops-chart-cell');cell.dataset.region=key;cell.dataset.coverage=r?.coverage||'uncollected';const label=Number.isFinite(v)?String(v):'—';cell.append(el('span','',label));const bar=el('i');bar.style.height=Number.isFinite(v)?`${44*v/max}px`:'0';cell.append(bar);cell.title=`${d.date} · ${name} · ${label} observed reports · ${r?.coverage||'uncollected'}`;cell.setAttribute('aria-label',cell.title);grid.append(cell);}
    }
    grid.append(el('div','ops-chart-label','Date (UTC)'));for(const d of days){const date=new Date(d.date+'T00:00:00Z');grid.append(el('div','ops-date',date.toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'})));}chart.append(grid);
    const values=Object.keys(cats).map(k=>count(days.map(d=>d.by_category?.[k]))), total=values.reduce((a,b)=>a+b,0), known=days.some(d=>Number.isFinite(d.total));
    Object.entries(cats).forEach(([k,label],i)=>{const card=el('div','ops-category');card.dataset.cat=k;card.append(el('span','',label),el('b','',known?String(values[i]):'—'));const bg=el('div','ops-catline'),bar=el('i');bar.style.width=`${total?values[i]/total*100:0}%`;bg.append(bar);card.append(bg);categories.append(card);});
  }
  window.addEventListener('crisis:extended',e=>{lastData=e.detail?.data||lastData;failed=!!e.detail?.failed;renderOperations();renderTrends();});
  document.querySelectorAll('[data-trend-days]').forEach(b=>b.addEventListener('click',()=>{period=Number(b.dataset.trendDays);document.querySelectorAll('[data-trend-days]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));renderTrends();}));
})();
