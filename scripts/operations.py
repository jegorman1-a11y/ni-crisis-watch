"""Public-source regional service watch. Not an official alerting service."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from html import unescape
import json
import re
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

NOW = datetime.now(timezone.utc)
MAX_BYTES = 4_000_000
REGIONS = {'ni': 'Northern Ireland', 'roi': 'Republic of Ireland', 'london': 'London'}
MET_LINK = 'https://www.metoffice.gov.uk/weather/warnings-and-advice/uk-warnings'
ME_LINK = 'https://www.met.ie/warnings-today.html'
TFL_RAIL = 'https://tfl.gov.uk/tube-dlr-overground/status/'
TFL_ROADS = 'https://tfl.gov.uk/traffic/status/'
FLOOD_LINK = 'https://check-for-flooding.service.gov.uk/'
UKPN_LINK = 'https://www.ukpowernetworks.co.uk/power-cut'
NIW_LINK = 'https://www.niwater.com/whats-happening-in-your-area/current-service-updates/'

def get(url):
    req = Request(url, headers={'User-Agent':'NI-Crisis-Watch/2.0 (personal public-data dashboard)',
                                'Accept':'application/json, application/xml, text/xml, text/html, */*'})
    with urlopen(req, timeout=12) as response:
        data = response.read(MAX_BYTES+1)
        if len(data) > MAX_BYTES:
            raise ValueError('Response exceeds size limit')
        return data

def timestamp(value):
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None

def plain(value):
    return re.sub(r'\s+', ' ', unescape(re.sub('<[^>]*>', ' ', str(value or '')))).strip()

def entry(title, severity, link, **extra):
    return {'title': title, 'severity': severity, 'url': link, **extra}

def metoffice(data, now, region):
    root = ET.fromstring(data)
    channel = root.find('channel')
    expected = 'Northern Ireland' if region == 'ni' else 'London & South East England'
    if root.tag != 'rss' or channel is None or expected not in (channel.findtext('title') or ''):
        raise ValueError('Unexpected Met Office RSS feed')
    out = []
    for item in channel.findall('item'):
        title, desc, link = [plain(item.findtext(k)) for k in ('title','description','link')]
        # London and South East England feed may contain warnings outside London.
        # If the description does not identify London, retain it conservatively and mark the broader area.
        if region == 'london' and ':' in desc and not re.search(r'\b(?:Greater London|London)\b', desc.split(':',1)[1], re.I):
            continue
        level = re.search(r'\b(red|amber|yellow) warning\b', title, re.I)
        if not level:
            raise ValueError('Unrecognised Met Office warning format')
        p = urlsplit(link)
        if p.scheme != 'https' or p.hostname not in {'www.metoffice.gov.uk','weather.metoffice.gov.uk'} or p.username or p.password:
            raise ValueError('Invalid Met Office warning link')
        color = level.group(1).lower()
        # Met Office warning titles and times may be future dated. Include current issued warnings.
        out.append(entry(title, 'red' if color=='red' else 'amber', link, detail=desc[:300], level=color))
    return out

def met_eireann(data, now):
    rows = json.loads(data)
    if not isinstance(rows,list):
        raise ValueError('Unexpected Met Éireann feed')
    out=[]
    for row in rows:
        expiry = timestamp(row.get('expiry'))
        onset = timestamp(row.get('onset'))
        level = str(row.get('level','')).lower()
        title = row.get('headline')
        if expiry is None or onset is None or level not in ('red','orange','yellow') or not isinstance(title,str) or not title:
            raise ValueError('Unrecognised warning format')
        if expiry <= now:
            continue
        # Provider's terms require unaltered headline/description. Do not republish description.
        out.append(entry(title,'red' if level=='red' else 'amber',ME_LINK,
                         level=level,start_at=onset.isoformat(),end_at=expiry.isoformat()))
    return out

def tfl_rail(data, now):
    rows=json.loads(data)
    if not isinstance(rows,list) or not rows:
        raise ValueError('Missing TfL line records')
    out=[]
    for row in rows:
        if not row.get('name') or not row.get('lineStatuses'):
            raise ValueError('Missing TfL line status')
        for st in row['lineStatuses']:
            desc=st.get('statusSeverityDescription')
            code=st.get('statusSeverity')
            if type(code) is not int or not isinstance(desc,str):
                raise ValueError('Unrecognised TfL status')
            if code in (10,18,20):
                continue    # Good Service, No Issues, Service Closed outside operating hours
            # Report no cause details, dates, affected stations or operational specifics.
            severity='amber' if code in (1,2,3,5,6,7,9,11,12,13,14,15,16,17) else 'advisory'
            item=entry(f"{plain(row['name'])}: {plain(desc)}",severity,TFL_RAIL)
            if item not in out:
                out.append(item)
    return out

def tfl_roads(data, now):
    rows=json.loads(data)
    if not isinstance(rows,list):
        raise ValueError('Unexpected TfL road records')
    count=0
    for row in rows:
        if not all(k in row for k in ('status','severity','startDateTime','endDateTime')):
            raise ValueError('Missing TfL road status')
        start,end=timestamp(row['startDateTime']),timestamp(row['endDateTime'])
        if start is None or end is None:
            raise ValueError('Missing disruption dates')
        if not (start<=now<end) or row['status'] not in ('Active','Active Long Term'):
            continue
        if row['severity'] in ('Serious','Severe','Critical') or row.get('hasClosures') is True:
            count+=1
    return [entry(f'{count} serious road disruption notice(s)', 'amber', TFL_ROADS)] if count else []

def london_flood(data, now):
    raw=json.loads(data)
    if not isinstance(raw,dict) or raw.get('meta',{}).get('publisher')!='Environment Agency' or not isinstance(raw.get('items'),list):
        raise ValueError('Unexpected Environment Agency records')
    levels={1:0,2:0,3:0}
    for row in raw['items']:
        level=row.get('severityLevel')
        if type(level) is not int or level not in (1,2,3,4):
            raise ValueError('Unrecognised flood alert severity')
        if level != 4:
            levels[level]+=1
    return [entry(f'{n} {title}', sev, FLOOD_LINK)
            for level,title,sev in ((1,'severe flood warning(s)','red'),(2,'flood warning(s)','amber'),(3,'flood alert(s)','amber'))
            if (n:=levels[level])]

def ukpn_power(data, now):
    raw=json.loads(data)
    records=raw.get('results') if isinstance(raw,dict) else None
    if not isinstance(records,list) or raw.get('total_count')!=len(records):
        raise ValueError('Incomplete UKPN snapshot')
    count=0
    for row in records:
        if 'powercuttype' not in row or 'postcodesaffected' not in row:
            raise ValueError('Missing UKPN fields')
        if row['powercuttype']!='Unplanned':
            continue
        # Only London postal districts; not the full Greater London boundary.
        if re.search(r'(?<![A-Z0-9])(?:EC|WC|NW|SW|SE|E|N|W)\d[A-Z0-9]*\b',str(row.get('postcodesaffected') or ''),re.I):
            count+=1
    # Aggregate notices, not assets, postcode coordinates or technical fault details.
    return [entry(f'{count} unplanned power cut notice(s)', 'amber', UKPN_LINK)] if count else []

class NIWaterParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.grid=False
        self.statuses={}
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=='div' and 'grid-container' in a.get('class','').split():
            self.grid=True
        if tag=='div' and 'grid-item' in a.get('class','').split():
            if not a.get('data-event-id') or not a.get('data-event-status') or not a.get('data-category'):
                raise ValueError('Unrecognised NI Water card')
            self.statuses[a['data-event-id']]=(a['data-event-status'],a['data-category'])

def niwater(data,now):
    p=NIWaterParser()
    p.feed(data.decode('utf-8'))
    if not p.grid or not p.statuses:
        # An empty first page may be a broken rendering, not proof of no incidents.
        raise ValueError('No recognisable NI Water notices')
    active=planned=0
    for status,category in p.statuses.values():
        if status.casefold()!='active':
            continue
        if category=='planned-maintenance':
            planned+=1
        else:
            active+=1
    out=[]
    if active:
        out.append(entry(f'{active} active water service notice(s) on results page','amber',NIW_LINK))
    if planned:
        out.append(entry(f'{planned} planned maintenance notice(s) on results page','advisory',NIW_LINK))
    return out

# Source records provide explicit scope, health, and a direct provider link. 
# Unsupported/authenticated sources are links only, not silently scraped.
AUTO = (
 ('ni','mo-ni','weather','Met Office',MET_LINK,'Northern Ireland','https://weather.metoffice.gov.uk/public/data/PWSCache/WarningsRSS/Region/ni',lambda d,n:metoffice(d,n,'ni'),'Issued weather warnings, including those for upcoming days.'),
 ('roi','met-ie','weather','Met Éireann',ME_LINK,'Republic of Ireland','https://www.met.ie/Open_Data/json/warning_IRELAND.json',met_eireann,'Issued land weather warnings, including upcoming days. Marine warnings at provider. Met Éireann open data.'),
 ('london','mo-london','weather','Met Office',MET_LINK,'London & South East England','https://weather.metoffice.gov.uk/public/data/PWSCache/WarningsRSS/Region/se',lambda d,n:metoffice(d,n,'london'),'Issued warnings mentioning London; source region also includes South East England.'),
 ('london','ea-flood','flood','Environment Agency',FLOOD_LINK,'Areas with London in county field','https://environment.data.gov.uk/flood-monitoring/id/floods?county=London',london_flood,'This uses Environment Agency flood and river level data from the real-time data API (Beta).'),
 ('london','tfl-rail','rail','Transport for London',TFL_RAIL,'Tube, DLR, Overground and Elizabeth line','https://api.tfl.gov.uk/Line/Mode/tube,dlr,overground,elizabeth-line/Status',tfl_rail,'TfL open data; service status, not an emergency warning.'),
 ('london','tfl-roads','roads','Transport for London',TFL_ROADS,'TfL road network','https://api.tfl.gov.uk/Road/all/Disruption',tfl_roads,'TfL open data; active serious and closure notices on the network, not all local roads.'),
 ('london','ukpn','power','UK Power Networks',UKPN_LINK,'London postal districts (partial Greater London coverage)','https://ukpowernetworks.opendatasoft.com/api/explore/v2.1/catalog/datasets/ukpn-live-faults/records?limit=100',ukpn_power,'UK Power Networks live faults, CC BY 4.0. Unplanned outage reports only; small outages may be omitted.'),
 ('ni','niwater','water','NI Water',NIW_LINK,'First public service updates results page',NIW_LINK,niwater,'Provider-labelled active notices and planned works on results page; not a comprehensive outage census.'),
)
MANUAL=(
 ('ni','nie','power','NIE Networks','https://powercheck.nienetworks.co.uk/','Northern Ireland','Live outage map; open dataset requires registration.'),
 ('ni','trafficwatch','roads','TrafficWatchNI','https://www.trafficwatchni.com/twni/traffic-news','Northern Ireland','Current official road reports. RSS notice dates were outdated; check provider directly.'),
 ('ni','translink','rail','Translink','https://www.translink.co.uk/service-incidents','Northern Ireland','Bus and rail operator updates.'),
 ('ni','stena-ni','ferry','Stena Line','https://www.stenaline.co.uk/customer-service/latest-sailing-updates/belfast-cairnryan','Belfast–Cairnryan','Check latest sailings before travel.'),
 ('roi','esb','power','ESB Networks','https://powercheck.esbnetworks.ie/','Republic of Ireland','PowerCheck outage map; small outages may not be listed.'),
 ('roi','uisce','water','Uisce Éireann','https://www.water.ie/in-your-area?map=supply-and-service-updates','Republic of Ireland','Local supply issues and notices.'),
 ('roi','tii','roads','Transport Infrastructure Ireland','https://traffic.tii.ie/','National road network','Traffic conditions and disruptions.'),
 ('roi','tfi','rail','Transport for Ireland','https://www.transportforireland.ie/plan-a-journey/service-updates/','Republic of Ireland','Rail, bus and other operator updates.'),
 ('roi','irish-ferries','ferry','Irish Ferries','https://www.irishferries.com/uk-en/sailing-updates/dublin-holyhead/','Dublin–Holyhead','Check specific sailings before travel.'),
 ('london','thames','water','Thames Water','https://www.thameswater.co.uk/network-latest','Thames Water supply area','Provider incident updates; wider than London.'),
 ('london','national-rail','rail','National Rail','https://www.nationalrail.co.uk/disruptions/','National Rail incl. London','Check individual routes and services.'),
)
def base(spec):
    region,id,category,name,url,scope,*rest=spec
    return {'id':id,'category':category,'name':name,'url':url,'scope':scope}
def auto_source(spec, old, now, fetch):
    b=base(spec)
    endpoint,parser,note=spec[6:]
    try:
        items=parser(fetch(endpoint),now)
        return {**b,'status':'ok','checked_at':now.isoformat(),'items':items,'note':note}
    except Exception as exc:
        print(f"Operations {b['id']}: {type(exc).__name__}: {str(exc)[:120]}")
        prior_time=timestamp(old.get('checked_at')) if old else None
        if prior_time and now-timedelta(hours=6) <= prior_time <= now:
            prior_items=[i for i in old.get('items',[]) if not i.get('end_at') or (timestamp(i['end_at']) or now)>now]
            return {**b,'status':'stale','checked_at':prior_time.isoformat(),'items':prior_items,'note':note+' Latest fetch failed; saved snapshot only.'}
        return {**b,'status':'unavailable','checked_at':None,'items':[],'note':note+' Latest fetch failed; check provider.'}

def collect(previous=None, now=None, fetch=None):
    now=now or datetime.now(timezone.utc)
    fetch=fetch or get
    previous=previous or {}
    prev={s['id']:s for reg in previous.get('regions',{}).values() for s in reg.get('sources',[]) if isinstance(s,dict) and 'id' in s}
    with ThreadPoolExecutor(max_workers=8) as executor:
        automatic=list(executor.map(lambda spec:auto_source(spec,prev.get(spec[1],{}),now,fetch),AUTO))
    out={}
    for key,name in REGIONS.items():
        sources=[source for spec,source in zip(AUTO,automatic) if spec[0]==key]
        sources.extend({**base(spec),'status':'manual','checked_at':None,'items':[],'note':spec[6]+' Open provider to check; not checked automatically.'} for spec in MANUAL if spec[0]==key)
        active=[item for s in sources if s['status']=='ok' for item in s['items']]
        live=sum(s['status']=='ok' for s in sources)
        unavailable=sum(s['status'] in ('stale','unavailable') for s in sources)
        manual=sum(s['status']=='manual' for s in sources)
        if any(i['severity']=='red' for i in active):
            status='red'; summary='Severe official warning returned.'
        elif any(i['severity']=='amber' for i in active):
            status='amber'; summary='Official warning or disruption notice returned.'
        elif not live or unavailable:
            status='unknown'; summary='Incomplete checks; current status not established.'
        else:
            status='green'; summary='No warning or significant disruption returned by checked feeds only.'
        summary+=f' {live} automated source(s) checked; {unavailable} unavailable/saved and {manual} check-direct. Not an all-clear.'
        out[key]={'name':name,'status':status,'summary':summary,'sources':sources}
    return {'generated_at':now.isoformat(),'regions':out}

if __name__ == '__main__':
    print(json.dumps(collect(), indent=2, ensure_ascii=False))
