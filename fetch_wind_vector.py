import urllib.request, json, datetime, time, math

STATION = '8720218'
BASE = 'https://api.tidesandcurrents.noaa.gov/api/prod/datagetter'

# Onshore axis at the St. Johns River entrance (Mayport): ~85 deg True (wind blowing FROM
# this bearing pushes straight up the inlet). Estimated from the NE Florida coastline bearing
# (Jacksonville Beach -> Fernandina Beach, perpendicular = 84.3 deg) and cross-checked against
# the river channel's own seaward heading (~92 deg) - both converge on "essentially due east,"
# consistent with published NE Florida storm-surge climatology (easterly winds = worst surge
# at Jacksonville/Mayport).
ONSHORE_BEARING = 85.0

def onshore_component(speed, direction):
    """Signed projection of the wind vector onto the onshore axis: full credit for wind
    FROM due east (blowing straight up the inlet), zero for alongshore (N/S) wind, negative
    (offshore, surge-reducing) for wind from the west. Proportional for every angle in between,
    not a binary onshore/offshore split."""
    if direction is None:
        return None
    return speed * math.cos(math.radians(direction - ONSHORE_BEARING))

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

daily = {}  # date -> list of (onshore_speed_component, onshore_gust_component)
start_date = datetime.date(1996, 1, 1)
end_date = datetime.date(2026, 11, 21)
cur = start_date
chunk_n = 0
while cur <= end_date:
    chunk_end = min(cur + datetime.timedelta(days=30), end_date)
    rows = fetch_chunk(cur, chunk_end)
    for row in rows:
        s, g, dirn = row.get('s'), row.get('g'), row.get('d')
        if s in (None, '') or dirn in (None, ''):
            continue
        speed = float(s)
        gust = float(g) if g not in (None, '') else speed
        direction = float(dirn)
        oc_speed = onshore_component(speed, direction)
        oc_gust = onshore_component(gust, direction)
        d = row['t'][:10]
        daily.setdefault(d, []).append((oc_speed, oc_gust))
    chunk_n += 1
    if chunk_n % 20 == 0:
        summary = {d: {'mean_onshore': sum(x[0] for x in v) / len(v),
                        'max_onshore_gust': max(x[1] for x in v)}
                   for d, v in daily.items()}
        with open('mayport_wind_vector.json', 'w') as f:
            json.dump(summary, f)
        print(f'{cur} .. {chunk_end}: {len(rows)} rows, total days so far {len(daily)}')
    cur = chunk_end + datetime.timedelta(days=1)
    time.sleep(0.4)

summary = {d: {'mean_onshore': sum(x[0] for x in v) / len(v),
                'max_onshore_gust': max(x[1] for x in v)}
           for d, v in daily.items()}
json.dump(summary, open('mayport_wind_vector.json', 'w'))
print('DONE, wrote mayport_wind_vector.json,', len(summary), 'days')
