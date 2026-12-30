import datetime as dt
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import incident_trends as trends

NOW = dt.datetime(2026, 12, 30, 18, tzinfo=dt.timezone.utc)


def report(region='ni', category='fatal', path='1', when=NOW, cached=False):
    return {'region': region, 'category': category, 'url': 'https://www.bbc.co.uk/' + path,
            'published_at': when.isoformat(), 'cached': cached}


def snapshot(when=NOW, reports=(), success=('ni', 'roi', 'london')):
    return {'generated_at': when.isoformat(), 'reports': list(reports),
            'sources': [{'region': r, 'status': 'ok' if r in success else 'unavailable'}
                        for r in trends.REGIONS]}


class TrendsTests(unittest.TestCase):
    def test_initial_gaps_are_not_zero(self):
        got = trends.collect(snapshot(reports=[report()]), now=NOW)
        self.assertEqual(len(got['days']), 30)
        self.assertEqual(got['days'][0]['total'], None)
        self.assertEqual(got['days'][0]['coverage'], 'uncollected')
        self.assertEqual(got['days'][-1]['total'], 1)
        self.assertEqual(got['days'][-1]['coverage'], 'partial')
        self.assertEqual(got['days'][-1]['regions']['roi']['count'], 0)
        self.assertEqual(got['days'][-1]['regions']['roi']['coverage'], 'partial')
        self.assertEqual(got['days'][-1]['by_category'], {'fatal':1,'serious':0,'emergency':0})

    def test_seed_observes_published_reports_not_imaginary_checks(self):
        earlier = NOW - dt.timedelta(days=1)
        seed = snapshot(NOW-dt.timedelta(hours=2), [report(when=earlier)])
        got = trends.collect(snapshot(success=()), now=NOW, seed=seed)
        day = got['days'][-2]
        self.assertEqual(day['total'], 1)
        self.assertEqual(day['coverage'], 'partial')
        self.assertEqual(day['regions']['ni']['successful_slots'], 0)
        self.assertEqual(day['regions']['roi']['count'], None)
        self.assertEqual(got['days'][-1]['total'], 0)
        self.assertEqual(got['days'][-1]['regions']['ni']['successful_slots'], 1)

    def test_repeated_and_cached_urls_count_once(self):
        first = trends.collect(snapshot(reports=[report(), report()]), now=NOW)
        later = NOW + dt.timedelta(days=1)
        second = trends.collect(snapshot(later, [report(cached=True)], success=()), first, later)
        self.assertEqual(second['days'][-2]['total'], 1)
        self.assertEqual(second['days'][-1]['total'], None)
        self.assertEqual(len(second['records']), 1)
        self.assertNotIn('url', second['records'][0])
        self.assertNotIn('title', second['records'][0])

    def test_slotted_coverage_and_midnight(self):
        # A full past day needs successful checks in each of 12 bins for all regions.
        prior = None
        midnight = NOW.replace(hour=0)
        for i in range(12):
            when = midnight + dt.timedelta(hours=2*i)
            prior = trends.collect(snapshot(when), prior, when)
        self.assertEqual(prior['days'][-1]['coverage'], 'partial')
        nextday = midnight + dt.timedelta(days=1)
        got = trends.collect(snapshot(nextday, success=()), prior, nextday)
        self.assertEqual(got['days'][-2]['coverage'], 'covered')
        self.assertEqual(got['days'][-2]['total'], 0)
        self.assertEqual(got['days'][-1]['coverage'], 'uncollected')

    def test_bad_and_expired_records_are_discarded(self):
        got = trends.collect(snapshot(reports=[report(), report(category='bogus'),
                            report(when=NOW+dt.timedelta(hours=1)), report(path='expired',
                            when=NOW-dt.timedelta(days=30))]), now=NOW)
        self.assertEqual(len(got['records']), 1)
        later = NOW + dt.timedelta(days=30)
        got = trends.collect(snapshot(later, success=()), got, later)
        self.assertFalse(got['records'])
        self.assertFalse(got['checks'])
        self.assertTrue(all(day['total'] is None for day in got['days']))

    def test_update_same_url_never_duplicates_across_dates(self):
        first = trends.collect(snapshot(reports=[report()]), now=NOW)
        later = NOW + dt.timedelta(days=1)
        second = trends.collect(snapshot(later, reports=[report(when=later,category='serious')]),
                                first, later)
        self.assertEqual(len(second['records']), 1)
        self.assertEqual(second['days'][-2]['by_category']['serious'], 1)
        self.assertEqual(second['days'][-1]['total'], 0)

if __name__ == '__main__':
    unittest.main()
