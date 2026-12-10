"""Patch the specific Nov22-28 2026 gap in cache/series/usgs_iv_6h_02235000_00060_6h.json -
confirmed via direct USGS query that real data exists for this whole period (768 real 15-min
readings), so this is a cache coverage gap, not a gauge outage. Fetches through data_store's own
_fetch_url/_retry (not a bare urllib call) and writes straight back into the persisted cache file
so this is fixed for every future reader, not just this one script run.
"""
import json, datetime
import data_store as ds

site, parm = '02235000', '00060'
start = datetime.date(2026, 11, 20)
end = datetime.date(2026, 11, 29)
url = (f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd={parm}'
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
        readings[dt] = float(v)

bins = {}
for dt, v in readings.items():
    bin6 = dt.replace(hour=(dt.hour // 6) * 6, minute=0, second=0, microsecond=0)
    bins.setdefault(bin6, []).append(v)
new_bins = {dt: sum(vs) / len(vs) for dt, vs in bins.items()}
print(f'fetched {len(new_bins)} new 6h bins, {min(new_bins)} to {max(new_bins)}')

path = 'cache/series/usgs_iv_6h_02235000_00060_6h.json'
cached = json.load(open(path))
before = len(cached)
cached.update({dt.isoformat(): v for dt, v in new_bins.items()})
json.dump(cached, open(path, 'w'))
print(f'patched {path}: {before} -> {len(cached)} entries')
