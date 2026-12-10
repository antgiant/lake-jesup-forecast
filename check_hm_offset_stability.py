"""Is native(00065) minus NAVD88(63160) a stable constant for Harney/Monroe, like it was for the
Jesup outlet gauge (-1.03ft, exact across 4 storms)? If so, the WHOLE project's history (1996-2026)
can be re-expressed in NAVD88 via a simple additive shift, without losing any pre-2010 data (63160
only exists from 2010-10-01 onward) and without needing to refit anything from scratch."""
import urllib.request, json, datetime
import data_store as ds

def fetch_series(site, pcode, start, end):
    url = f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd={pcode}&startDT={start}&endDT={end}&format=json'
    def _raw():
        return json.loads(ds._fetch_url(url, timeout=30, headers={'User-Agent': 'jesup-crest-model research'}).decode())
    data = ds.cached_blob(f'hm_offset_{site}_{pcode}_{start}_{end}', _raw)
    ts = data.get('value', {}).get('timeSeries', [])
    if not ts:
        return {}
    out = {}
    for v in ts[0]['values'][0]['value']:
        if v['value'] in (None, '', 'Ice', 'Eqp'):
            continue
        dt = datetime.datetime.fromisoformat(v['dateTime'])
        out[dt.replace(tzinfo=None)] = float(v['value'])
    return out

# Sample several well-spaced windows across the 2010-2026 overlap period
windows = [
    ('2011-03-01', '2011-03-05'),
    ('2014-06-01', '2014-06-05'),
    ('2017-09-20', '2017-09-26'),  # Irma
    ('2020-01-01', '2020-01-05'),
    ('2022-10-05', '2022-10-10'),  # Ian
    ('2024-10-17', '2024-10-22'),  # Milton
    ('2026-10-01', '2026-10-05'),
]

for site, label in [('02234000', 'Harney'), ('02234500', 'Monroe')]:
    print(f'\n=== {label} ({site}) ===')
    offsets = []
    for start, end in windows:
        native = fetch_series(site, '00065', start, end)
        navd88 = fetch_series(site, '63160', start, end)
        common = sorted(set(native) & set(navd88))
        if not common:
            print(f'  {start} to {end}: no overlapping timestamps')
            continue
        diffs = [native[t] - navd88[t] for t in common]
        mean_diff = sum(diffs) / len(diffs)
        spread = max(diffs) - min(diffs)
        offsets.append(mean_diff)
        print(f'  {start} to {end}: n={len(common)}  mean(native-navd88)={mean_diff:.3f}  spread={spread:.4f}')
    if offsets:
        print(f'  -> offsets across windows: {[round(o,3) for o in offsets]}')
        print(f'  -> range: {max(offsets)-min(offsets):.4f} ft')
