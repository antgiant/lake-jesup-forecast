import urllib.request, json, datetime, sys
import data_store as ds

def check(site, label, start, end):
    url = f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd=00065&startDT={start}&endDT={end}&format=json'
    data = ds.cached_blob(f'resolution_gap2_{site}_{start}_{end}',
                           lambda: json.loads(ds._fetch_url(url, timeout=30).decode()))
    ts = data['value']['timeSeries']
    if not ts:
        print(f'{label}: no data'); return
    vals = ts[0]['values'][0]['value']
    readings = {}
    for v in vals:
        dt_local = datetime.datetime.fromisoformat(v['dateTime'])
        dt = dt_local.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        readings[dt] = float(v['value'])
    bins = {}
    for dt, val in readings.items():
        bin6 = dt.replace(hour=(dt.hour // 6) * 6, minute=0, second=0, microsecond=0)
        bins.setdefault(bin6, []).append(val)
    gaps = [max(vs) - sum(vs)/len(vs) for vs in bins.values()]
    overall_max = max(readings.values())
    max_of_means = max(sum(vs)/len(vs) for vs in bins.values())
    print(f'{label}: max within-bin gap={max(gaps):.3f} ft, mean gap={sum(gaps)/len(gaps):.3f} ft, '
          f'true max={overall_max:.3f}, max-of-bin-means={max_of_means:.3f}, overall gap={overall_max-max_of_means:.3f} ft')

check('02234000', 'Harney, Ian (Oct 6-10 2022)', '2022-10-06', '2022-10-10')
check('02234500', 'Monroe, Ian (Oct 6-10 2022)', '2022-10-06', '2022-10-10')
check('02234000', 'Harney, Milton (Oct 16-20 2024)', '2024-10-16', '2024-10-20')
check('02234500', 'Monroe, Milton (Oct 16-20 2024)', '2024-10-16', '2024-10-20')
