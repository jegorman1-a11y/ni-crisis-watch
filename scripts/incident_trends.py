#!/usr/bin/env python3
"""Rolling observed *news report* volumes, not a count of events or people.

Only metadata from the existing sanitized regional incident feed is stored.
A day with insufficient collection evidence is explicitly partial/uncollected.
No original headlines, locations or source report URLs enter the history.
"""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from urllib.parse import urlsplit


REGIONS = ('ni', 'roi', 'london')
CATEGORIES = ('fatal', 'serious', 'emergency')
HISTORY_DAYS = 30
SLOTS_PER_DAY = 12  # Existing workflow scheduled every two hours (UTC).
NOTE = (
    'Observed selected news report volumes, not unique incidents, deaths or '
    'casualties. Publication dates in UTC; follow-up articles may count separately. '
    'Covered means at least one successful regional feed check in each of the '
    '12 scheduled two-hour windows; it does not mean exhaustive reporting. '
    'Partial days may undercount; uncollected days are missing, not zero. '
    'The current day is always partial when collecting.'
)


def stamp(value):
    try:
        when = datetime.fromisoformat(value)
        if when.tzinfo is None:
            return None
        return when.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        return None


def day_value(value):
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def rows(value):
    return value if isinstance(value, list) else []


def valid_fingerprint(value):
    return (
        isinstance(value, str) and len(value) == 64
        and all(ch in '0123456789abcdef' for ch in value)
    )


def fingerprint(region, url):
    """A stable report ID, scoped to a region to mirror the live feed counts."""
    if not isinstance(url, str):
        return None
    try:
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or not parsed.hostname:
            return None
    except ValueError:
        return None
    # Collector already strips tracking params/fragments. Ignore them defensively.
    return sha256((region + ':' + parsed.hostname.lower() + parsed.path).encode()).hexdigest()


def collect(incidents, previous=None, now=None, seed=None):
    """Combine current sanitized snapshot, optional preceding snapshot and prior history.

    Pass the previous value of the `incident_trends` field as previous.
    Use seed for the initial backfill from a previous/initial incident snapshot.
    This function is pure and never fetches additional data.
    """
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    today = now.date()
    first = today - timedelta(days=HISTORY_DAYS-1)
    previous = previous if isinstance(previous, dict) else {}
    reports = {}
    checks = {}
    # Retain just the countable record metadata; no text or original links.
    for record in rows(previous.get('records')):
        if not isinstance(record, dict):
            continue
        rid, day = record.get('id'), day_value(record.get('date'))
        region, category = record.get('region'), record.get('category')
        if (valid_fingerprint(rid) and day and first <= day <= today
                and region in REGIONS and category in CATEGORIES):
            reports[rid] = {'id': rid, 'date': day.isoformat(), 'region': region,
                            'category': category}
    for entry in rows(previous.get('checks')):
        if not isinstance(entry, dict):
            continue
        day, region = day_value(entry.get('date')), entry.get('region')
        slots = entry.get('slots')
        if day and first <= day <= today and region in REGIONS and isinstance(slots, list):
            checks.setdefault((day.isoformat(), region), set()).update(
                n for n in slots if type(n) is int and 0 <= n < SLOTS_PER_DAY
            )

    for snapshot in (seed, incidents):
        if not isinstance(snapshot, dict):
            continue
        collected = stamp(snapshot.get('generated_at'))
        if not collected or collected > now:
            continue
        if first <= collected.date() <= today:
            for source in rows(snapshot.get('sources')):
                if not isinstance(source, dict):
                    continue
                region = source.get('region')
                if region in REGIONS and source.get('status') == 'ok':
                    checks.setdefault((collected.date().isoformat(), region), set()).add(collected.hour//2)
        for row in rows(snapshot.get('reports')):
            if not isinstance(row, dict):
                continue
            region, category = row.get('region'), row.get('category')
            published = stamp(row.get('published_at'))
            if (region not in REGIONS or category not in CATEGORIES or not published
                    or published > collected or not first <= published.date() <= today):
                continue
            rid = fingerprint(region, row.get('url'))
            if rid is None:
                continue
            # A URL belongs to one publication day. Feeds sometimes refresh
            # publication metadata on updated articles; keep earliest observed date.
            day = min(published.date().isoformat(), reports.get(rid, {}).get('date', '9999-12-31'))
            reports[rid] = {'id': rid, 'date': day, 'region': region, 'category': category}

    # A daily total only sums known regional counts; missing regions leave total
    # explicitly partial, even if all known regions show zero. Null means absent.
    daily = {}
    for record in reports.values():
        bucket = daily.setdefault((record['date'], record['region']), {c: 0 for c in CATEGORIES})
        bucket[record['category']] += 1
    days = []
    for offset in range(HISTORY_DAYS):
        day = (first + timedelta(days=offset)).isoformat()
        regions = {}
        for region in REGIONS:
            key = (day, region)
            categories = daily.get(key)
            slots = len(checks.get(key, set()))
            if categories is None and not slots:
                regions[region] = {'count': None, 'by_category': None, 'coverage': 'uncollected',
                                   'successful_slots': 0}
            else:
                categories = categories or {c: 0 for c in CATEGORIES}
                covered = slots == SLOTS_PER_DAY and day != today.isoformat()
                regions[region] = {'count': sum(categories.values()), 'by_category': categories,
                                   'coverage': 'covered' if covered else 'partial',
                                   'successful_slots': slots}
        known = [v for v in regions.values() if v['count'] is not None]
        category_counts = {c: sum(v['by_category'][c] for v in known) for c in CATEGORIES} if known else None
        coverage = ('uncollected' if not known else
                    'covered' if all(v['coverage'] == 'covered' for v in regions.values()) else
                    'partial')
        days.append({'date': day, 'total': sum(v['count'] for v in known) if known else None,
                     'by_category': category_counts, 'coverage': coverage, 'regions': regions})

    return {
        'schema': 1, 'generated_at': now.isoformat(), 'days': days,
        'records': sorted(reports.values(), key=lambda r: (r['date'], r['region'], r['id'])),
        'checks': [{'date': d, 'region': r, 'slots': sorted(s)}
                   for (d, r), s in sorted(checks.items()) if s],
        'note': NOTE,
    }
