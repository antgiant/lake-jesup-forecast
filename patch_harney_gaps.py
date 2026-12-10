"""Patch two real historical gaps in the root-level harney_6h.json (backtest_personal2.py's deep
historical source) - confirmed via direct USGS query that real data exists for both
(2008-08-25..09-05, TS Fay; 2022-09-28..10-06, Ian), so these are snapshot-completeness gaps, not
genuine gauge outages. NOT cache/series/harney_native.json - that's a retention-pruned 35-day
rolling cache (by design, for live trend charts), it would just prune this data right back out.
Native datum (no offset), 6-hour-mean bins, matching harney_6h.json's own established convention.
"""
import json, datetime
import data_store as ds

WINDOWS = [
    (datetime.date(2008, 8, 25), datetime.date(2008, 9, 5)),
    (datetime.date(2022, 9, 28), datetime.date(2022, 10, 6)),
]

path = 'harney_6h.json'
cached = json.load(open(path))
before = len(cached)

for start, end in WINDOWS:
    url = (f'https://waterservices.usgs.gov/nwis/iv/?sites=02234000&parameterCd=00065'
           f'&startDT={start.isoformat()}&endDT={end.isoformat()}&format=json')
    raw = json.loads(ds._retry(lambda: ds._fetch_url(url, timeout=60)))
    readings = {}
    for ts in raw.get('value', {}).get('timeSeries', []):
        for row in ts.get('values', [{}])[0].get('value', []):
            v = row.get('value')
            if v in (None, '', 'Ice', 'Eqp'):
                continue
            dt_local = datetime.datetime.fromisoformat(row['dateTime'])
            dt = dt_local.astimezone(datetime.timezone.utc).replace(tzinfo=None)
            readings[dt] = float(v)  # native datum, no offset - matches harney_6h.json's own convention
    bins = {}
    for dt, v in readings.items():
        bin6 = dt.replace(hour=(dt.hour // 6) * 6, minute=0, second=0, microsecond=0)
        bins.setdefault(bin6, []).append(v)
    new_n = 0
    for dt, vs in bins.items():
        key = dt.isoformat()
        if key not in cached:
            new_n += 1
        cached[key] = sum(vs) / len(vs)
    print(f'{start} to {end}: {len(readings)} raw readings, {new_n} new 6h bins added')

json.dump(cached, open(path, 'w'))
print(f'patched {path}: {before} -> {len(cached)} entries')
