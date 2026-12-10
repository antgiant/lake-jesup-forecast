import urllib.request, json, datetime
import data_store as ds

url = 'https://waterservices.usgs.gov/nwis/iv/?sites=02234000&parameterCd=00065&startDT=2022-10-06&endDT=2022-10-10&format=json'
data = ds.cached_blob('resolution_gap_harney_ian', lambda: json.loads(ds._fetch_url(url, timeout=30).decode()))
vals = data['value']['timeSeries'][0]['values'][0]['value']
readings = {}
for v in vals:
    dt_local = datetime.datetime.fromisoformat(v['dateTime'])
    dt = dt_local.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    readings[dt] = float(v['value'])

bins = {}
for dt, val in readings.items():
    bin6 = dt.replace(hour=(dt.hour // 6) * 6, minute=0, second=0, microsecond=0)
    bins.setdefault(bin6, []).append(val)

print(f'{"6h bin start (UTC)":<20}{"mean":>8}{"max":>8}{"min":>8}{"max-mean gap":>14}')
for b in sorted(bins):
    vs = bins[b]
    mean_v = sum(vs) / len(vs)
    print(f'{str(b):<20}{mean_v:>8.3f}{max(vs):>8.3f}{min(vs):>8.3f}{max(vs) - mean_v:>14.3f}')

overall_max = max(readings.values())
print(f'\ntrue max over whole period (any 15-min reading): {overall_max:.3f}')
print(f'max of any 6h-bin MEAN: {max(sum(vs)/len(vs) for vs in bins.values()):.3f}')
print(f'gap: {overall_max - max(sum(vs)/len(vs) for vs in bins.values()):.3f} ft')
