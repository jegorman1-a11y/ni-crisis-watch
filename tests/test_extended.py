import importlib.util
import pathlib
import datetime as dt
import email.utils
import unittest

P=pathlib.Path(__file__).resolve().parents[1]/'scripts'/'extended.py'
spec=importlib.util.spec_from_file_location('extended',P)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class ExtendedTests(unittest.TestCase):
 def test_price_strict(self):
  oil='Average home heating oil price in Northern Ireland on 26 November 2026 300 litres average £296.62 500 litres average £485.36 900 litres average £861.68'
  pump='Petrol Average price 146.7p 26 November 2026 Diesel Average price 179.0p 26 November 2026'
  p=m.extract_prices(oil,pump)
  self.assertEqual(p['oil']['value'],861.68)
  self.assertEqual(p['petrol']['value'],146.7)
  self.assertEqual(p['diesel']['value'],179.0)
 def test_mislabelled_price_absent(self):
  p=m.extract_prices('900 litres £861.68', 'Diesel average price free today')
  self.assertEqual(p['status'],'unavailable')
 def test_rss_future_excluded(self):
  future=email.utils.format_datetime(m.NOW+dt.timedelta(days=1),usegmt=True)
  xml=f'<rss><channel><item><title>Tomorrow news</title><link>https://example.org/x</link><pubDate>{future}</pubDate></item></channel></rss>'.encode()
  self.assertEqual(m.parse_rss(xml,'test'),[])
 def test_rss_recent_included(self):
  recent=email.utils.format_datetime(m.NOW-dt.timedelta(hours=1),usegmt=True)
  xml=f'<rss><channel><item><title>Recent news</title><link>https://example.org/x</link><pubDate>{recent}</pubDate></item></channel></rss>'.encode()
  self.assertEqual([item['title'] for item in m.parse_rss(xml,'test')],['Recent news'])
 def test_weather_labels(self):
  self.assertFalse(m.is_recent(None))
if __name__=='__main__':unittest.main()
