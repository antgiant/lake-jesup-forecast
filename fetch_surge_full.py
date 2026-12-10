import urllib.request, json, datetime, time

STATION = '8720218'
BASE = 'https://api.tidesandcurrents.noaa.gov/api/prod/datagetter'

def fetch_year(product, key, year, extra=''):
    params = (f'station={STATION}&product={product}&datum=MLLW&time_zone=gmt&units=english'
              f'&format=json&begin_date={year}0101&end_date={year}1231{extra}')
    for attempt in range(4):
        try:
            data = json.loads(urllib.request.urlopen(f'{BASE}?{params}', timeout=30).read().decode())
            return {row['t']: float(row['v']) for row in data.get(key, []) if row.get('v')}
        except Exception as e:
            print(f'  {year} retry: {e}')
            time.sleep(4)
    return {}

daily_surge = {}
for year in range(1996, 2027):
    obs = fetch_year('hourly_height', 'data', year)
    pred = fetch_year('predictions', 'predictions', year, extra='&interval=h')
    n = 0
    for t, v in obs.items():
        if t in pred:
            d = t[:10]
            daily_surge.setdefault(d, []).append(v - pred[t])
            n += 1
    print(year, '->', n, 'matched hourly readings')
    time.sleep(1)

daily_mean_surge = {d: sum(v) / len(v) for d, v in daily_surge.items()}
json.dump(daily_mean_surge, open('mayport_surge_full.json', 'w'))
print('wrote mayport_surge_full.json,', len(daily_mean_surge), 'days')
