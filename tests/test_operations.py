import datetime as dt
import json
import pathlib
import sys
import unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]/'scripts'))
import operations as o

NOW=dt.datetime(2026,12,30,19,30,tzinfo=dt.timezone.utc)

def packed(value):
    return json.dumps(value).encode()

class TestOperations(unittest.TestCase):
    def test_london_weather_filter_and_real_link(self):
        data=b'''<rss><channel><title>Met Office warnings for London &amp; South East England</title>
        <item><title>Yellow warning of snow affecting London &amp; South East England</title><link>https://www.metoffice.gov.uk/weather/warnings-and-advice/uk-warnings#?date=2027-01-01&amp;id=test</link><description>Yellow warning: Greater London, Hampshire</description></item>
        <item><title>Yellow warning of rain affecting London &amp; South East England</title><link>https://www.metoffice.gov.uk/weather/warnings-and-advice/uk-warnings</link><description>Yellow warning: Oxfordshire</description></item>
        </channel></rss>'''
        items=o.metoffice(data,NOW,'london')
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]['level'],'yellow')
        self.assertIn('#?date=',items[0]['url'])

    def test_roi_expiry_and_level(self):
        active={'expiry':'2026-12-31T00:00:00Z','onset':'2026-12-30T18:00:00Z','level':'orange','headline':'Rain warning for Ireland'}
        end={**active,'expiry':'2026-12-30T19:00:00Z'}
        self.assertEqual([x['severity'] for x in o.met_eireann(packed([active,end]),NOW)],['amber'])
        with self.assertRaises(ValueError):
            o.met_eireann(packed({'error':'unavailable'}),NOW)

    def test_tfl_not_normal_or_future(self):
        rail=[{'name':'Bakerloo','lineStatuses':[{'statusSeverity':10,'statusSeverityDescription':'Good Service'}]},
              {'name':'Central','lineStatuses':[{'statusSeverity':6,'statusSeverityDescription':'Severe Delays','reason':'not republished'}]}]
        self.assertEqual(o.tfl_rail(packed(rail),NOW),[o.entry('Central: Severe Delays','amber',o.TFL_RAIL)])
        active={'status':'Active','severity':'Serious','startDateTime':'2026-12-30T15:00:00Z','endDateTime':'2026-12-30T20:00:00Z'}
        ended={**active,'endDateTime':'2026-12-30T18:00:00Z'}
        planned={**active,'status':'Scheduled'}
        self.assertEqual(len(o.tfl_roads(packed([active,ended,planned]),NOW)),1)
        self.assertIn('1 serious',o.tfl_roads(packed([active,ended,planned]),NOW)[0]['title'])

    def test_flood_severity_and_power_scope(self):
        self.assertEqual([x['severity'] for x in o.london_flood(packed({'meta':{'publisher':'Environment Agency'},'items':[{'severityLevel':1},{'severityLevel':4}]}),NOW)],['red'])
        raw={'total_count':4,'results':[
            {'powercuttype':'Unplanned','postcodesaffected':'EC3M 1'},
            {'powercuttype':'Unplanned','postcodesaffected':'NR20 1'},
            {'powercuttype':'Restored','postcodesaffected':'W1 2'},
            {'powercuttype':'Unplanned','postcodesaffected':'SE1 9, BR2 6'}]}
        self.assertIn('2 unplanned',o.ukpn_power(packed(raw),NOW)[0]['title'])
        with self.assertRaises(ValueError):
            o.ukpn_power(packed({**raw,'total_count':10}),NOW)

    def test_water_aggregate_active_only(self):
        data=b'''<div class="row grid-container"><div class="grid-item" data-event-id="1" data-event-status="Active" data-category="burst-main"></div>
        <div class="grid-item" data-event-id="2" data-event-status="Closed" data-category="burst-main"></div>
        <div class="grid-item" data-event-id="3" data-event-status="Active" data-category="planned-maintenance"></div></div>'''
        self.assertEqual([i['severity'] for i in o.niwater(data,NOW)],['amber','advisory'])
        with self.assertRaises(ValueError):
            o.niwater(b'<html>Access denied</html>',NOW)

    def test_failed_feeds_never_green_and_cache_expires(self):
        def nofeed(url):
            raise OSError('test')
        old={'regions':{'ni':{'sources':[{'id':'mo-ni','checked_at':(NOW-dt.timedelta(hours=2)).isoformat(),'items':[{'title':'Saved notice','severity':'red','url':o.MET_LINK}]}]}}}
        result=o.collect(old,NOW,nofeed)
        ni=result['regions']['ni']
        self.assertEqual(ni['status'],'unknown')
        self.assertEqual(ni['sources'][0]['status'],'stale')
        self.assertEqual(ni['sources'][0]['items'][0]['title'],'Saved notice')
        stale=o.collect(result,NOW+dt.timedelta(hours=7),nofeed)
        self.assertEqual(stale['regions']['ni']['sources'][0]['status'],'unavailable')
        self.assertEqual(stale['regions']['ni']['sources'][0]['items'],[])
        self.assertTrue(any(s['status']=='manual' for s in ni['sources']))

if __name__=='__main__':
    unittest.main()
