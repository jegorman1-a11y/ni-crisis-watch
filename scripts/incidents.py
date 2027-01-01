#!/usr/bin/env python3
"""Collect recent serious regional reporting, not emergency dispatch data."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
import json
import re
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'incidents.json'
NOW = datetime.now(timezone.utc)
WINDOW_HOURS = 72
FEEDS = (
    ('ni', 'Northern Ireland', 'BBC News NI', 'https://feeds.bbci.co.uk/news/northern_ireland/rss.xml', ('bbc.co.uk','bbc.com')),
    ('roi', 'Republic of Ireland', 'RTÉ Ireland', 'https://www.rte.ie/feeds/rss/?index=/news/ireland/', ('rte.ie',)),
    ('london', 'London', 'BBC News London', 'https://feeds.bbci.co.uk/news/england/london/rss.xml', ('bbc.co.uk','bbc.com')),
)
# Explicit locality evidence only. A regional desk alone does not establish where something happened.
PLACES = {
 'ni': r'northern ireland|\bni\b|belfast|derry|londonderry|newry|lisburn|bangor|ballymena|antrim|armagh|enniskillen|omagh|cookstown|coleraine|portrush|portstewart|larne|carrickfergus|strabane|dungannon|craigavon|lurgan|portadown|downpatrick|castlewellan|dundrum|kilkeel|ballycastle|newtownards|magherafelt|limavady|holywood|comber|county down|co down|county tyrone|co tyrone|county fermanagh|co fermanagh|psni|police service of northern ireland',
 'roi': r'republic of ireland|\birish republic\b|dublin|cork|galway|limerick|waterford|wexford|kilkenny|sligo|donegal|mayo|meath|westmeath|wicklow|kildare|laois|offaly|longford|roscommon|leitrim|cavan|monaghan|louth|tipperary|clare|kerry|carlow|garda[ií]?|gardaí|garda siochana|an garda',
 'london': r'london|westminster|camden|hackney|islington|haringey|barnet|enfield|waltham forest|redbridge|havering|barking|dagenham|newham|tower hamlets|greenwich|lewisham|southwark|lambeth|wandsworth|merton|sutton|croydon|bromley|bexley|kingston upon thames|richmond upon thames|hounslow|hillingdon|ealing|brent|harrow|kensington|chelsea|fulham|hammersmith|battersea|dulwich|clapham|peckham|streatham|brixton|woolwich|stratford|tooting|tottenham|heathrow|metropolitan police|\bmet police\b',
}
PLACE = {k:re.compile(r'(?<!\w)(?:'+v+r')(?!\w)',re.I) for k,v in PLACES.items()}
# High-confidence incident descriptions, not routine crime/court reporting, obituaries or speculation.
EXCLUDE = re.compile(r'\b(?:anniversary|decades ago|years ago|historic(?:al)?|state papers|obituar\w*|funeral|tributes? (?:paid|to|pour)|could (?:have been|be) killed|would have died|\binquest\b|\bsentenced\b|\bjailed\b|\btrial\b|\bin court\b|\bmemorial\b|\bremembrance\b|\bdocumentary\b|\bfilm\b|\bnovel\b|\bfiction\b|\bpodcast\b|\bfootball\b|\bsport\b|\bdies aged\b|\bdead in\b|\bcelebrity\b|\bforecast\b)\b', re.I)
VIOLENCE = re.compile(r'\b(?:murder\w*|homicide|shoot(?:ing|ings)|shot dead|stab\w*|terror\w*|arson attack|violent attack|assault\w*|bomb\w*)\b',re.I)
FATAL = re.compile(r'\b(?:fatal(?:ly)?|dies|died|dead|death(?:s)?|killed|drown\w*|body (?:found|recovered|discovered))\b',re.I)
FIRE = re.compile(r'\b(?:fire|blaze|explosion|firefighters)\b',re.I)
ROAD = re.compile(r'\b(?:crash|collision|road accident|road traffic incident)\b',re.I)
WATER = re.compile(r'\b(?:drown\w*|water|river|sea|lake|reservoir)\b',re.I)
INJURY = re.compile(r'\b(?:serious(?:ly)? injur\w*|critical(?:ly)? injur\w*|taken to hospital|hospitalised|hospitalized|life[- ]threatening|critically ill)\b',re.I)
EMERGENCY = re.compile(r'\b(?:major incident|evacuat\w*|rescue operation|building collapse|declared emergency|severe flood\w*|major power outage|major fire|gas explosion)\b',re.I)

def plain(s):
    return re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]*>', ' ', s or ''))).strip()

def published(s):
    try:
        d = parsedate_to_datetime(s)
        if d.tzinfo is None: return None
        return d.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        return None

def in_window(d, now):
    return d is not None and now-timedelta(hours=WINDOW_HOURS) <= d <= now

def url_for_source(url, hosts):
    try:
        p=urlsplit(url)
        valid=p.scheme=='https' and p.hostname and not p.username and not p.password and any(p.hostname==h or p.hostname.endswith('.'+h) for h in hosts)
        return urlunsplit((p.scheme,p.netloc,p.path,'','')) if valid else None
    except ValueError:
        return None

def classify(title, desc, region):
    if EXCLUDE.search(title): return None
    if re.search(r"\b(?:19[0-9]{2}|20[0-1][0-9]|last year|years ago|formerly|former (?:prime minister|taoiseach)|state papers)\b",title+" "+desc,re.I): return None
    if re.search(r"\b(?:statistics|spike in|rise in|warns of|record number|family thank|family thanks|love for those|collusion)\b",title,re.I): return None
    full=f'{title} {desc}'
    # Exclude explicit cross-border stories unless the headline itself also establishes the target region.
    if not PLACE[region].search(full): return None
    if region=='ni' and re.search(r'\brepublic of ireland\b|\bgarda[ií]?\b',title,re.I): return None
    if region=='roi' and re.search(r'\bnorthern ireland\b|\bpsni\b',title,re.I): return None
    if region=='london' and re.search(r'\b(?:cuba|ukraine|gaza|iran|israel|abroad)\b',title,re.I): return None
    # Use short, non-sensational summaries. Never expose violent incident methods,
    # specific attack locations, injury/death totals or event times.
    if VIOLENCE.search(title) or (FATAL.search(title) and VIOLENCE.search(desc)):
        return ('fatal','Fatal incident / police investigation') if FATAL.search(full) or re.search(r'\bmurder\w*|homicide\b',title,re.I) else ('serious','Serious police investigation')
    if FATAL.search(title) and (FIRE.search(full) or ROAD.search(full) or WATER.search(full) or re.search(r'\b(?:police|garda[ií]?|emergency services|rescue|incident|accident|body (?:found|recovered|discovered))\b',full,re.I)):
        if VIOLENCE.search(desc): return 'fatal','Fatal incident / police investigation'
        if FIRE.search(full): return 'fatal','Fatal fire reported'
        if ROAD.search(full): return 'fatal','Fatal road incident reported'
        if WATER.search(full): return 'fatal','Fatal water incident reported'
        return 'fatal','Fatal incident reported'
    if INJURY.search(title) and (ROAD.search(full) or FIRE.search(full) or VIOLENCE.search(full) or re.search(r'\b(?:police|garda[ií]?|emergency services|incident|collapse)\b',full,re.I)):
        if VIOLENCE.search(full): return 'serious','Serious police investigation'
        if FIRE.search(full): return 'serious','Serious fire reported'
        if ROAD.search(full): return 'serious','Serious road incident reported'
        return 'serious','Serious injury incident reported'
    if EMERGENCY.search(title):
        if VIOLENCE.search(full): return 'emergency','Major emergency reported'
        if FIRE.search(full): return 'emergency','Major fire / evacuation reported'
        return 'emergency','Major emergency / disruption reported'
    return None

def brief_headline(title, desc, category, label):
    """Add confirmed headline context without reproducing sensitive incident detail."""
    full = title + ' ' + desc
    # For violent reports, only describe public investigative developments.
    # Never include names, methods, event times, exact locations or counts.
    if 'police investigation' in label or VIOLENCE.search(full):
        if 'police investigation' not in label:
            return label
        if re.search(r'\b(?:no|not|without)\b.{0,30}\b(?:arrest\w*|charg\w*)\b', title, re.I):
            return 'Police investigating reported death' if category == 'fatal' else 'Police investigating serious incident'
        if re.search(r'\b(?:charged|charges brought)\b', title, re.I):
            return 'Charge reported in death investigation' if category == 'fatal' else 'Charge reported in serious incident investigation'
        if re.search(r'\barrest(?:ed|s?)\b', title, re.I):
            return 'Arrest reported in death investigation' if category == 'fatal' else 'Arrest reported in serious incident investigation'
        if re.search(r'\bappeal(?:s|ed|ing)?\b', title, re.I):
            return 'Police appeal over reported death' if category == 'fatal' else 'Police appeal over serious incident'
        return 'Police investigating reported death' if category == 'fatal' else 'Police investigating serious incident'
    if category == 'fatal' and WATER.search(full) and re.search(r'\b(?:body|person|man|woman)\b.{0,45}\bidentified\b', title, re.I):
        return 'Person identified after fatal water incident'
    if category == 'fatal' and ROAD.search(full):
        return 'Fatal road collision reported'
    if category == 'serious' and ROAD.search(full):
        return 'Serious road collision reported'
    if category == 'emergency' and re.search(r'\bbuilding collapse\b', full, re.I):
        return 'Major emergency: building collapse reported'
    if category == 'emergency' and re.search(r'\b(?:severe flood\w*|major power outage)\b', full, re.I):
        return 'Major flooding reported' if re.search(r'\bsevere flood\w*\b', full, re.I) else 'Major power outage reported'
    return label

def parse_feed(data, feed, now=NOW):
    key, region, source, _, hosts = feed
    root=ET.fromstring(data)
    if root.tag!='rss' or root.find('channel') is None:
        raise ValueError('Expected RSS channel')
    result=[]; seen=set()
    for item in root.findall('./channel/item')[:100]:
        title=plain(item.findtext('title'))
        desc=plain(item.findtext('description'))
        date=published(item.findtext('pubDate'))
        link=url_for_source(item.findtext('link',''),hosts)
        if not title or not link or link in seen or not in_window(date,now): continue
        classification=classify(title,desc,key)
        if not classification: continue
        category,label=classification
        sensitive_police = 'police investigation' in label
        label=brief_headline(title,desc,category,label)
        # City/county context for accidents only; the map itself remains regional.
        if not sensitive_police and not VIOLENCE.search(title+' '+desc):
            place=PLACE[key].search(title) or PLACE[key].search(desc)
            if place:
                name=place.group(0)
                if name.casefold() not in ('ni','psni','garda','gardai','gardaí','met police','metropolitan police','police service of northern ireland','northern ireland','republic of ireland','irish republic','london'):
                    label += ' · '+name.title()
        seen.add(link)
        result.append({'region':key,'category':category,'title':label,'source':source,
            'url':link,'published_at':date.isoformat(),'cached':False})
    return sorted(result,key=lambda x:x['published_at'],reverse=True)[:15]

def fetch(feed):
    req=Request(feed[3],headers={'User-Agent':'NI-Crisis-Watch/2.0 (public news dashboard)','Accept':'application/rss+xml, application/xml, text/xml, */*'})
    with urlopen(req,timeout=12) as r: return r.read(1500000)

def collect(previous=None, now=NOW, getter=fetch):
    previous=previous or {}
    old={x['region']:x for x in previous.get('sources',[])}
    def one(feed):
        key,region,source,url,_=feed
        try:
            rows=parse_feed(getter(feed),feed,now)
            return {'region':key,'name':region,'source':source,'url':url,'status':'ok','last_success':now.isoformat(),'report_count':len(rows)}, rows
        except Exception as e:
            print(f'{source}: {type(e).__name__}: {e}')
            rows=[]
            for row in previous.get('reports',[]):
                try: d=datetime.fromisoformat(row['published_at'])
                except (ValueError,TypeError,KeyError): continue
                if row.get('region')==key and in_window(d,now): rows.append(dict(row,cached=True))
            return {'region':key,'name':region,'source':source,'url':url,'status':'unavailable','last_success':old.get(key,{}).get('last_success'),'report_count':None}, rows
    with ThreadPoolExecutor(max_workers=3) as pool:
        pairs=list(pool.map(one,FEEDS))
    return {'schema':1,'generated_at':now.isoformat(),'window_hours':WINDOW_HOURS,
            'sources':[p[0] for p in pairs],
            'reports':sorted((r for p in pairs for r in p[1]),key=lambda x:x['published_at'],reverse=True),
            'note':'Selected serious news reports, not verified incidents or official emergency dispatch. Publication time only. Markers represent regions, not incident locations. A report count is not a casualty or unique incident count.'}

def main():
    try: previous=json.loads(OUT.read_text())
    except (OSError,ValueError): previous={}
    data=collect(previous)
    temp=OUT.with_suffix('.tmp')
    temp.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')
    temp.replace(OUT)
    print('Regional incident report counts:',[(s['name'],s['status'],s['report_count']) for s in data['sources']])

if __name__=='__main__': main()
