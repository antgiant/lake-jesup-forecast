import urllib.request, json, datetime, time

STATION = '8720218'
BASE = 'https://api.tidesandcurrents.noaa.gov/api/prod/datagetter'

def fetch_chunk(start, end):
    params = (f'station={STATION}&product=wind&time_zone=gmt&units=english'
              f'&format=json&begin_date={start:%Y%m%d}&end_date={end:%Y%m%d}')
    for attempt in range(4):
        try:
            data = json.loads(urllib.request.urlopen(f'{BASE}?{params}', timeout=30).read().decode())
            return data.get('data', [])
        except Exception as e:
            print(f'  {start} retry: {e}')
            time.sleep(4)
    return []

daily_wind = {}  # date -> list of (speed_mph, gust_mph)
start_date = datetime.date(1996, 1, 1)
end_date = datetime.date(2026, 11, 21)
cur = start_date
chunk_n = 0
while cur <= end_date:
    chunk_end = min(cur + datetime.timedelta(days=30), end_date)
    rows = fetch_chunk(cur, chunk_end)
    for row in rows:
        s, g = row.get('s'), row.get('g')
        if s in (None, ''):
            continue
        d = row['t'][:10]
        daily_wind.setdefault(d, []).append((float(s), float(g) if g not in (None, '') else float(s)))
    chunk_n += 1
    if chunk_n % 20 == 0:
        print(f'{cur} .. {chunk_end}: {len(rows)} rows, total days so far {len(daily_wind)}')
        with open('mayport_wind_daily.json', 'w') as f:
            json.dump({d: {'mean': sum(x[0] for x in v)/len(v), 'max_gust': max(x[1] for x in v)}
                       for d, v in daily_wind.items()}, f)
    cur = chunk_end + datetime.timedelta(days=1)
    time.sleep(0.4)

daily_summary = {d: {'mean': sum(x[0] for x in v)/len(v), 'max_gust': max(x[1] for x in v)}
                 for d, v in daily_wind.items()}
json.dump(daily_summary, open('mayport_wind_daily.json', 'w'))
print('DONE, wrote mayport_wind_daily.json,', len(daily_summary), 'days')
