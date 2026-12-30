(() => {
  'use strict';
  const root=document.getElementById('incident-watch');
  if(!root)return;
  const regions={ni:'Northern Ireland',roi:'Republic of Ireland',london:'London'};
  const fmt=v=>{const d=new Date(v);return Number.isFinite(d.getTime())?d.toLocaleString('en-GB',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',timeZone:'Europe/London'})+' UK/Ireland':'Unavailable';};
  const rowBox=root.querySelector('#iw-feed'), status=root.querySelector('#iw-status'), sourceNote=root.querySelector('#iw-source-note');
  const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined)n.textContent=txt;return n};
  const validLink=s=>{try{let u=new URL(s);return u.protocol==='https:'&&!u.username&&!u.password&&['bbc.co.uk','bbc.com','rte.ie'].some(h=>u.hostname===h||u.hostname.endsWith('.'+h));}catch{return false;}};
  let data=null,filter='all',failed=false,busy=false,extendedData=null,tickerKey='';
  const ticker=document.getElementById('ops-ticker-track'),viewport=document.getElementById('ops-ticker-viewport'),pause=document.getElementById('ops-ticker-pause');
  function sizeTicker(){if(!ticker||!viewport)return;const distance=Math.max(0,ticker.scrollWidth-viewport.clientWidth);ticker.style.setProperty('--ticker-distance',`-${distance}px`);ticker.style.setProperty('--ticker-duration',`${Math.max(12,distance/40+8)}s`);ticker.dataset.static=String(distance===0);}
  function renderTicker(rows,warn){if(!ticker)return;const key=JSON.stringify([warn,rows.map(r=>r.url)]);if(key===tickerKey)return;tickerKey=key;ticker.replaceChildren();if(warn)ticker.append(el('span','', 'Feed partially unavailable or stale · check source links'));
    for(const r of rows){const a=el('a',r.category,`${regions[r.region]} · ${r.title} · ${fmt(r.published_at)}${r.cached?' · Saved':''}`);a.href=r.url;a.target='_blank';a.rel='noopener noreferrer';ticker.append(a);}
    if(!rows.length&&!warn)ticker.append(el('span','','No matching reports in the rolling 72-hour feed; not an all-clear.'));sizeTicker();
  }
  pause?.addEventListener('click',()=>{const paused=pause.getAttribute('aria-pressed')!=='true';pause.setAttribute('aria-pressed',String(paused));pause.textContent=paused?'Resume':'Pause';ticker.closest('.ops-ticker').dataset.paused=String(paused);});
  window.addEventListener('resize',sizeTicker);
  function render(){
    const now=Date.now(),when=Date.parse(data?.generated_at),stale=!Number.isFinite(when)||now-when>6*3600000||when>now+600000;
    const sources=Array.isArray(data?.sources)?data.sources:[];
    const rows=(Array.isArray(data?.reports)?data.reports:[]).filter(r=>Object.hasOwn(regions,r.region)&&['fatal','serious','emergency'].includes(r.category)&&validLink(r.url)&&Date.parse(r.published_at)<=now&&Date.parse(r.published_at)>=now-72*3600000).sort((a,b)=>Date.parse(b.published_at)-Date.parse(a.published_at));
    const unavailable=Object.keys(regions).filter(k=>sources.find(s=>s.region===k)?.status!=='ok');
    renderTicker(rows,failed||stale||unavailable.length>0);
    for(const [k,name] of Object.entries(regions)){
      const list=rows.filter(r=>r.region===k),missing=unavailable.includes(k),warn=failed||stale||missing;
      const pin=root.querySelector('.iw-map-region[data-region="'+k+'"]');
      const metric=root.querySelector('.iw-metric[data-region="'+k+'"]');
      const count=warn?(list.length?list.length+'*':'—'):String(list.length);
      pin.querySelector('.iw-pin').textContent=count;
      pin.dataset.tone=warn?'unknown':list.some(r=>r.category==='fatal')?'fatal':list.some(r=>r.category==='serious')?'serious':list.length?'emergency':'empty';
      pin.setAttribute('aria-pressed',String(filter===k));pin.setAttribute('aria-label',name+': '+(warn?'source unavailable or stale; ':'')+list.length+' published reports. Filter report list.');
      metric.querySelector('b').textContent=count;
      metric.querySelector('.iw-metric-status').textContent=warn?(list.length?'saved reports':'unavailable'):'reports';
    }
    const good=sources.filter(s=>s.status==='ok').length;
    status.classList.toggle('warn',failed||stale||unavailable.length>0);
    status.textContent=failed?'Refresh failed · showing saved data':!data?'Waiting for published feed':stale?'Stale data · last collected '+fmt(data.generated_at):'Collected '+fmt(data.generated_at)+' · '+good+'/3 sources available';
    root.querySelectorAll('.iw-filter').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.filter===filter)));
    rowBox.replaceChildren();
    let visible=rows.filter(r=>filter==='all'||r.region===filter);
    if(!visible.length){
      const affected=filter==='all'?unavailable.length>0:unavailable.includes(filter);
      rowBox.append(el('div','iw-empty',failed||stale||affected?'Latest reports unavailable for part or all of this selection. Check original sources.':'No matching serious reports in the selected feeds over the last 72 hours. This is not an all-clear.'));
    }
    for(const r of visible){
      const entry=el('article','iw-entry '+r.category);entry.append(el('span','iw-dot'));
      const body=el('div');const link=el('a','',r.title+' ↗');link.href=r.url;link.target='_blank';link.rel='noopener noreferrer';
      const info=el('small','',regions[r.region]+' · '+r.source+' · Published '+fmt(r.published_at)+(r.cached||failed||stale?' · Saved report':''));
      body.append(link,info);entry.append(body);rowBox.append(entry);
    }
    sourceNote.replaceChildren();
    for(const [i,k] of Object.keys(regions).entries()){
      const s=sources.find(x=>x.region===k);
      if(i)sourceNote.append(document.createTextNode(' · '));
      const link=el('a','',s?.source||regions[k]);
      const official={ni:'https://www.bbc.co.uk/news/northern_ireland',roi:'https://www.rte.ie/news/ireland/',london:'https://www.bbc.co.uk/news/england/london'};
      link.href=official[k];link.target='_blank';link.rel='noopener noreferrer';
      sourceNote.append(link,document.createTextNode(s?.status==='ok'&&!stale&&!failed?' ✓':' unavailable/stale'));
    }
    if(failed||stale||unavailable.length)sourceNote.append(document.createTextNode(' · *Saved, not current.'));
  }
  async function refresh(){
    if(busy)return;busy=true;
    try{
      const res=await fetch('data/extended.json?t='+Date.now(),{cache:'no-store'});
      if(!res.ok)throw Error('HTTP '+res.status);
      const extended=await res.json();
      let result=extended.incidents;
      // Bootstrap only until the first scheduled extended feed refresh.
      if(!result&&!data){const seed=await fetch('data/incidents.json',{cache:'no-store'});if(!seed.ok)throw Error('Initial feed unavailable');result=await seed.json();}
      else if(!result&&data){result=data;}
      if(result.schema!==1||!Array.isArray(result.sources)||!Array.isArray(result.reports))throw Error('Unexpected feed');
      data=result;extendedData=extended;failed=false;
    }catch{failed=true;}finally{busy=false;render();window.dispatchEvent(new CustomEvent('crisis:extended',{detail:{data:extendedData,failed}}));}
  }
  root.querySelectorAll('.iw-filter,.iw-map-region').forEach(b=>b.addEventListener('click',()=>{
    filter=b.dataset.filter||b.dataset.region;render();
  }));
  root.querySelector('.iw-refresh').addEventListener('click',refresh);
  refresh();setInterval(refresh,5*60*1000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
})();
