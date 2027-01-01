"""Publish a pre-rendered, script-independent smart-TV view from public snapshots."""
import json
from pathlib import Path
from html import escape
from datetime import datetime, timezone
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
REGIONS = [('ni', 'Northern Ireland', 35.9, 48.2), ('roi', 'Republic of Ireland', 23.9, 63), ('london', 'London', 75.4, 81.2)]
CSS = '''
*{box-sizing:border-box}html,body{margin:0;background:#08131f;color:#eaf5f8;font:16px Arial,sans-serif;line-height:1.4}
body{padding:16px}a{color:#b6e7ff}header{border-bottom:1px solid #37576c;padding:0 0 12px;margin-bottom:14px}header a{float:right;margin-left:20px}header strong,.eyebrow{color:#80e2c8;letter-spacing:1px}.muted,small{color:#a6bfcb}small{display:block;font-size:13px}h1{font-size:28px;margin:2px 0}h2{font-size:22px;margin:0 0 8px}h3{font-size:17px;margin:0 0 8px}.section{border:1px solid #36566a;border-radius:14px;background:#102234;padding:16px;margin-bottom:14px}.row{display:table;width:100%;table-layout:fixed}.half{display:table-cell;vertical-align:top;width:50%;padding:8px}.third{display:table-cell;width:33.33%;vertical-align:top;padding:8px}.box{border:1px solid #37576c;border-radius:8px;background:#142b3a;padding:10px;margin-bottom:8px}.metric{font-size:28px;color:#80e2c8;font-weight:bold}.map{position:relative;width:100%;max-width:430px;margin:0 auto}.map img{display:block;width:100%;height:auto}.pin{position:absolute;margin:-17px 0 0 -17px;width:34px;height:34px;line-height:32px;text-align:center;border:1px solid #82b7ba;background:#214a52;color:white;border-radius:50%;font-weight:bold}.pin.fatal{background:#672d34;border-color:#ff8279;box-shadow:0 0 13px #ff8279}.pin.serious{background:#624b24;border-color:#ffc46b}.pin.emergency{background:#245673;border-color:#8bcbef}.map-label{position:absolute;white-space:nowrap;color:#fff;text-shadow:0 1px 3px #000;font-size:12px;line-height:1.1}.map-label.ni{margin:0 0 0 23px}.map-label.roi,.map-label.london{transform:translateX(-100%);margin:0 0 0 -22px}.report{border-bottom:1px solid #315063;padding:10px 4px}.report a{text-decoration:none;font-weight:bold}.dot{display:inline-block;width:9px;height:9px;border-radius:100%;background:#8bcbef;margin-right:8px}.dot.fatal{background:#ff8279}.dot.serious{background:#ffc46b}.warn{color:#ffc46b}.source{font-size:14px;margin:6px 0}.source ul{margin:4px 0 8px;padding-left:20px}table.weather{width:100%;border-collapse:collapse}table.weather th,table.weather td{text-align:left;border-bottom:1px solid #315063;padding:5px}.foot{font-size:12px;color:#a6bfcb;margin-top:9px}.stale{color:#ffc46b}
@media(max-width:720px){.row,.half,.third{display:block;width:100%}.half,.third{padding:5px}header a{float:none;display:inline-block;margin:5px 12px 0 0}.map-label{font-size:11px}}
'''

def e(value):
    return escape(str(value if value is not None else '—'), quote=True)

def link(url, label):
    url = str(url or '')
    try:
        parsed = urlsplit(url)
        if parsed.scheme in ('http', 'https') and parsed.netloc:
            return '<a href="' + e(url) + '">' + e(label) + '</a>'
    except ValueError:
        pass
    return e(label)

def stamp(value):
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).astimezone(timezone.utc).strftime('%d %b %Y, %H:%M UTC')
    except (ValueError, TypeError):
        return 'Not available'

def render(data):
    snapshot = data.get('generated_at')
    generated = stamp(snapshot)
    try:
        epoch = int(datetime.fromisoformat(snapshot.replace('Z','+00:00')).timestamp() * 1000)
    except (ValueError, TypeError, AttributeError):
        epoch = 0
    incident = data.get('incidents') or {}
    reports = incident.get('reports') or []
    sources = {s['region']: s for s in incident.get('sources', []) if 'region' in s}
    names = {key: name for key, name, _, _ in REGIONS}
    parts = ['<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="300"><title>NI Crisis Watch | Smart TV</title><style>', CSS, '</style></head><body>']
    parts += ['<header><a href="/">Full dashboard</a><a href="/tv">Reload now</a><strong>NI CRISIS WATCH · SMART TV</strong><div id="fresh">Published snapshot: ', e(generated), ' · screen reloads every 5 minutes</div><small id="screen-time">Data collection is scheduled every 30 minutes; delays are possible.</small></header>']
    parts += ['<section class="section"><div class="eyebrow">REGIONAL NEWS MONITORING · LAST 72 HOURS</div><h1>Serious incident watch</h1><small>Collected ', e(stamp(incident.get('generated_at'))), ' · selected public news reports</small><div class="row"><div class="half"><div class="map"><img src="/incident-map.svg" alt="Regional map of Ireland and Great Britain">']
    for key, name, x, y in REGIONS:
        s = sources.get(key, {})
        available = s.get('status') == 'ok'
        count = s.get('report_count') if available else None
        categories = {r.get('category') for r in reports if r.get('region') == key}
        tone = next((t for t in ('fatal', 'serious', 'emergency') if t in categories), '') if available else ''
        pos = f'left:{x}%;top:{y}%'
        parts += [f'<span class="pin {tone}" style="{pos}">{e(count)}</span><span class="map-label {key}" style="{pos}">{e(name)}</span>']
    parts += ['</div><div class="foot">Regional markers, not individual incident locations · Natural Earth map</div></div><div class="half"><div class="row">']
    for key, name, _, _ in REGIONS:
        s = sources.get(key, {})
        ok = s.get('status') == 'ok'
        count = s.get('report_count') if ok else None
        parts += ['<div class="third"><div class="box"><div class="metric">', e(count), '</div>', e(name), '<small>', e('reports · source checked' if ok else 'Source unavailable or saved'), '</small></div></div>']
    parts += ['</div><h3>LATEST REPORTS</h3>']
    for report in reports[:8]:
        cat = report.get('category')
        tone = cat if cat in ('fatal', 'serious', 'emergency') else ''
        parts += ['<div class="report"><span class="dot ', tone, '"></span>', link(report.get('url'), report.get('title', 'Selected news report')), '<small>', e(names.get(report.get('region'), 'Regional')), ' · ', e(report.get('source')), ' · ', e(stamp(report.get('published_at'))), ' · saved report' if report.get('cached') else '', '</small></div>']
    if not reports:
        parts += ['<p>No selected reports in the published snapshot. This is not an all-clear.</p>']
    parts += ['<small>BBC News NI · RTÉ Ireland · BBC News London</small></div></div><div class="foot">Counts represent selected news reports, not casualties or unique incidents. Not official emergency alerts. No reports does not mean no danger.</div></section>']
    operations = data.get('operations') or {}
    parts += ['<section class="section"><div class="eyebrow">OFFICIAL SOURCE MONITORING</div><h2>Regional operations centre</h2><small>Snapshot ', e(stamp(operations.get('generated_at'))), ' · verify current warnings and provider status</small><div class="row">']
    for key, name, _, _ in REGIONS:
        region = (operations.get('regions') or {}).get(key, {})
        parts += ['<div class="third"><div class="box"><h3>', e(name), '</h3><small>', e(region.get('summary', 'Source coverage unavailable.')), '</small>']
        for source in region.get('sources', []):
            status = source.get('status')
            state = {'ok':'Checked', 'manual':'Check directly', 'stale':'Saved · latest check failed', 'unavailable':'Unavailable'}.get(status, 'Unknown')
            parts += ['<div class="source">', link(source.get('url'), source.get('name', 'Official source')), ' · ', e(state), '<small>', e(stamp(source.get('checked_at'))) if source.get('checked_at') else '', '</small>']
            if source.get('items'):
                parts += ['<ul>']
                for item in source['items'][:5]:
                    parts += ['<li>', link(item.get('url'), item.get('title', 'Notice')), '<small>', e(item.get('detail', '')), '</small></li>']
                parts += ['</ul>']
            parts += ['</div>']
        parts += ['</div></div>']
    parts += ['</div><div class="foot">Warnings are dated snapshots, including upcoming notices. Always confirm current validity with the provider. Not a regional all-clear.</div></section>']
    parts += ['<section class="section"><h2>Weather outlook &amp; fuel prices</h2><div class="row">']
    for place in ('County Down','London'):
        forecast = (data.get('weather') or {}).get(place, {})
        parts += ['<div class="third"><div class="box"><h3>', e(place), '</h3>']
        if forecast.get('status') == 'ok':
            parts += ['<table class="weather"><tr><th>Date</th><th>Low / high °C</th><th>Rain</th></tr>']
            for day in forecast.get('days', [])[:5]:
                parts += ['<tr><td>', e(day.get('date')), '</td><td>', e(day.get('min_c')), ' / ', e(day.get('max_c')), '</td><td>', e(day.get('rain_pct')), '%</td></tr>']
            parts += ['</table><small>Model-based forecast, not official warnings.</small>']
        else:
            parts += ['<p>Latest forecast unavailable.</p>']
        parts += ['</div></div>']
    fuel = data.get('fuel') or {}
    parts += ['<div class="third"><div class="box"><h3>NI fuel prices</h3>']
    for key, label in [('oil','Heating oil'),('petrol','Petrol'),('diesel','Diesel')]:
        item = fuel.get(key) or {}
        parts += ['<div class="report">', e(label), ': <b>', e(item.get('value')), '</b> ', e(item.get('unit','')), '<small>', e(item.get('observed_date','Date unavailable')), ' · saved / stale' if item.get('saved') or item.get('stale') else '', '</small></div>']
    parts += ['<small>NI averages, not individual supplier quotes.</small></div></div></div></section>']
    threat = (data.get('security') or {}).get('threat') or {}
    parts += ['<section class="section"><h2>Security watch</h2><small>', e(threat.get('source','Official source')), ' · ', e(stamp(threat.get('verified_at'))), ' · ', e(threat.get('status','unavailable')), '</small><div class="row">']
    for key, name in [('ni','NI-related terrorism in Northern Ireland'),('uk','UK national threat level')]:
        level = (threat.get('levels') or {}).get(key) or {}
        parts += ['<div class="half"><div class="box">', e(name), '<div class="metric">', e(level.get('level')), '</div></div></div>']
    parts += ['</div>', link(threat.get('source_url'), 'Official threat level'), '</section><footer class="foot">NI Crisis Watch is informational and not an emergency service. For emergencies call 999 or 112. <a href="/">Full interactive dashboard, detailed forecasts, trends, health and library</a>.</footer>']
    # Optional ES5 clock and fallback reload; all data above is already HTML.
    parts += ['<script>(function(){var now=new Date();var el=document.getElementById("screen-time");var p=function(n){return n<10?"0"+n:String(n);};if(el){el.innerHTML="Screen opened "+p(now.getUTCHours())+":"+p(now.getUTCMinutes())+" UTC · data collection scheduled every 30 min";}var t=', str(epoch), ';if(!t||now.getTime()-t>5400000){document.getElementById("fresh").className="stale";document.getElementById("fresh").innerHTML+=" · DATA MAY BE STALE";}window.setTimeout(function(){window.location.replace("/tv?reload="+new Date().getTime());},300000);})();</script></body></html>']
    return ''.join(parts)

if __name__ == '__main__':
    snapshot = json.loads((ROOT / 'data' / 'extended.json').read_text(encoding='utf-8'))
    html = render(snapshot)
    assert '<iframe' not in html and 'http-equiv="refresh"' in html
    (ROOT / 'tv.html').write_text(html, encoding='utf-8')
    print('Rendered static TV dashboard:', snapshot.get('generated_at'))
