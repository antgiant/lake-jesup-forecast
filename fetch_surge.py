import urllib.request, json, datetime, time

STATION = '8720218'  # Mayport, FL - mouth of the St Johns River
BASE = 'https://api.tidesandcurrents.noaa.gov/api/prod/datagetter'

events = [
    ('1998-03-10', 10), ('1999-11-02', 10), ('2002-09-06', 10), ('2008-09-01', 10),
    ('2017-09-23', 10), ('2022-10-07', 10), ('2022-11-10', 4), ('2024-10-19', 10),
]
windows = []
for date_str, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    start = anchor - datetime.timedelta(days=win + 15)
    end = anchor + datetime.timedelta(days=win + 5)
    windows.append((start, end))
windows.append((datetime.date(2022, 1, 1), datetime.date(2022, 12, 31)))

def fetch_chunk(product, key, start, end):
    params = (f'station={STATION}&product={product}&datum=MLLW&time_zone=gmt&units=english'
              f'&format=json&begin_date={start:%Y%m%d}&end_date={end:%Y%m%d}')
    for attempt in range(4):
        try:
            data = json.loads(urllib.request.urlopen(f'{BASE}?{params}', timeout=30).read().decode())
            return {row['t']: float(row['v']) for row in data.get(key, []) if row.get('v')}
        except Exception as e:
            print('  retry', e)
            time.sleep(4)
    return {}

def fetch(product, key, start, end):
    out = {}
    cur = start
    while cur <= end:
        chunk_end = min(cur + datetime.timedelta(days=30), end)
        out.update(fetch_chunk(product, key, cur, chunk_end))
        cur = chunk_end + datetime.timedelta(days=1)
        time.sleep(0.5)
    return out

daily_surge = {}
for start, end in windows:
    obs = fetch('water_level', 'data', start, end)
    pred = fetch('predictions', 'predictions', start, end)
    n = 0
    for t, v in obs.items():
        if t in pred:
            d = t[:10]
            daily_surge.setdefault(d, []).append(v - pred[t])
            n += 1
    print(start, end, '->', n, 'matched readings')
    time.sleep(1)

daily_mean_surge = {d: sum(v) / len(v) for d, v in daily_surge.items()}
json.dump(daily_mean_surge, open('mayport_surge.json', 'w'))
print('wrote mayport_surge.json,', len(daily_mean_surge), 'days')
