import datetime as dt
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import incidents

NOW=dt.datetime(2026,12,30,18,0,tzinfo=dt.timezone.utc)

def rss(*items):
    root=ET.Element('rss')
    channel=ET.SubElement(root,'channel')
    for title,description,link,date in items:
        item=ET.SubElement(channel,'item')
        for name,value in [('title',title),('description',description),('link',link),('pubDate',date)]:
            ET.SubElement(item,name).text=value
    return ET.tostring(root)

class IncidentTests(unittest.TestCase):
    def test_serious_traffic_and_fire(self):
        self.assertEqual(incidents.classify('Man dies in Belfast house fire','Emergency services responded','ni'),('fatal','Fatal fire reported'))
        self.assertEqual(incidents.classify('Several taken to hospital after London tower block fire','Firefighters attended','london'),('serious','Serious fire reported'))
        self.assertEqual(incidents.classify('Major incident declared in Dublin','Building collapse','roi'),('emergency','Major emergency / disruption reported'))

    def test_reject_unrelated_and_historical(self):
        self.assertIsNone(incidents.classify('Famous actor dies aged 93','Family pays tribute in Belfast','ni'))
        self.assertIsNone(incidents.classify('Blair refused to examine Dublin Monaghan bomb collusion','1973 bombings','roi'))
        self.assertIsNone(incidents.classify('Man dies in shooting in Republic of Ireland','Gardaí confirmed','ni'))
        self.assertIsNone(incidents.classify('Major emergency reported','No geographic evidence','london'))
        self.assertIsNone(incidents.classify('Met police warns of spike in deaths','Last year','london'))

    def test_violent_summary_omits_details(self):
        self.assertEqual(incidents.classify('Second teen arrested over London boy’s death','Police found stab wounds','london'),('fatal','Fatal incident / police investigation'))
        self.assertEqual(incidents.classify('Investigation after London stabbing','Police are investigating','london'),('serious','Serious police investigation'))

    def test_brief_headlines_keep_violent_details_out(self):
        self.assertEqual(incidents.brief_headline('Second teen arrested over London boy’s death','Police found stab wounds','fatal','Fatal incident / police investigation'), 'Arrest reported in death investigation')
        self.assertEqual(incidents.brief_headline('No arrests after death in London','Police are investigating','fatal','Fatal incident / police investigation'), 'Police investigating reported death')
        self.assertEqual(incidents.brief_headline('Person identified after Mayo drowning','Rescue services attended','fatal','Fatal water incident reported'), 'Person identified after fatal water incident')
        self.assertEqual(incidents.brief_headline('Man dies in Belfast house fire','Emergency services responded','fatal','Fatal fire reported'), 'Fatal fire reported')
        data=rss(('Second teen arrested over London boy’s death','Police found stab wounds','https://www.bbc.co.uk/news/article/1','Wed, 30 Dec 2026 17:00:00 GMT'))
        reports=incidents.parse_feed(data,incidents.FEEDS[2],NOW)
        self.assertEqual(reports[0]['title'],'Arrest reported in death investigation')
        self.assertNotIn('stab',reports[0]['title'].lower())
        self.assertNotIn('London',reports[0]['title'])

    def test_filter_age_links_and_duplicates(self):
        required=('Man dies in Belfast fire','Emergency services','https://www.bbc.co.uk/news/article/1','Wed, 30 Dec 2026 17:00:00 GMT')
        items=rss(required,required,(*required[:2],'https://notbbc.co.uk/x',required[3]),(*required[:2],'https://www.bbc.co.uk/news/article/2','Wed, 30 Dec 2026 19:00:00 GMT'),(*required[:2],'https://www.bbc.co.uk/news/article/3','Fri, 25 Dec 2026 16:00:00 GMT'),(*required[:2],'https://www.bbc.co.uk/news/article/4',''))
        got=incidents.parse_feed(items,incidents.FEEDS[0],NOW)
        self.assertEqual(len(got),1)
        self.assertEqual(got[0]['title'],'Fatal fire reported · Belfast')
        self.assertFalse(got[0]['cached'])

    def test_failed_source_preserves_recent_reports_not_zero(self):
        previous={'sources':[{'region':'ni','last_success':NOW.isoformat()}],'reports':[{'region':'ni','category':'fatal','title':'Fatal fire reported','source':'BBC News NI','url':'https://www.bbc.co.uk/news/a','published_at':NOW.isoformat(),'cached':False}]}
        def getter(feed):
            if feed[0]=='ni':raise OSError('unavailable')
            return rss()
        result=incidents.collect(previous,NOW,getter)
        self.assertEqual(result['sources'][0]['status'],'unavailable')
        self.assertIsNone(result['sources'][0]['report_count'])
        self.assertTrue(result['reports'][0]['cached'])
        self.assertEqual(result['sources'][1]['report_count'],0)
        self.assertEqual(result['sources'][1]['status'],'ok')

if __name__=='__main__':unittest.main()
