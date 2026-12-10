"""
Mayport (NOAA 8720218) surge - observed hourly tide minus predicted tide - aggregated to 6-hour
means, for Personal 2.0. Reuses the verified hourly_height + predictions(interval=h) + datum=MLLW
pattern from predict_jesup_crest.py's fetch_mayport_surge_history (the 6-min products cap at 31
days/request, but hourly_height/predictions allow full-year requests), fetched year by year
1996-2026, but keeping the HOURLY values instead of collapsing straight to a daily mean.
"""
import urllib.request, json, datetime, time

STATION = '8720218'
BASE = 'https://api.tidesandcurrents.noaa.gov/api/prod/datagetter'

def fetch_year(product, json_key, year, extra=''):
    params = (f'station={STATION}&product={product}&datum=MLLW&time_zone=gmt&units=english'
              f'&format=json&begin_date={year}0101&end_date={year}1231{extra}')
    for attempt in range(4):
        try:
            data = json.loads(urllib.request.urlopen(f'{BASE}?{params}', timeout=30).read().decode())
            return {row['t']: float(row['v']) for row in data.get(json_key, []) if row.get('v') not in (None, '')}
        except Exception as e:
            print(f'  {year} {product} retry: {e}')
            time.sleep(4)
    return {}

if __name__ == '__main__':
    hourly_surge = {}
    for year in range(1996, datetime.date.today().year + 1):
        obs = fetch_year('hourly_height', 'data', year)
        pred = fetch_year('predictions', 'predictions', year, extra='&interval=h')
        n = 0
        for t, v in obs.items():
            if t in pred:
                hourly_surge[t] = v - pred[t]
                n += 1
        print(year, '->', n, 'matched hourly readings')
        time.sleep(1)

    bins = {}
    for t, v in hourly_surge.items():
        dt = datetime.datetime.strptime(t, '%Y-%m-%d %H:%M')
        bin6 = dt.replace(hour=(dt.hour // 6) * 6)
        bins.setdefault(bin6, []).append(v)
    out = {dt.isoformat(): round(sum(vs) / len(vs), 3) for dt, vs in sorted(bins.items())}
    json.dump(out, open('mayport_surge_6h.json', 'w'))
    print('wrote mayport_surge_6h.json,', len(out), 'bins')
