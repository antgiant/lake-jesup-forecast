import urllib.request, json, time, sys

grid = json.load(open('basin_grid_points.json'))
YEARS = range(1996, 2027)
DELAY = 1.5  # seconds between requests - respectful of the free public IEM service

try:
    with open('basin_grid_mrms.json') as f:
        result = json.load(f)
except FileNotFoundError:
    result = {}

total_calls = len(grid) * len(list(YEARS))
done = 0
start_time = time.time()

for lat, lon in grid:
    key = f'{lat},{lon}'
    if key not in result:
        result[key] = {}
    for year in YEARS:
        ykey = str(year)
        if ykey in result[key]:
            done += 1
            continue
        start = f'{year}-01-01'
        end = f'{year}-12-31'
        url = f'https://mesonet.agron.iastate.edu/iemre/multiday/{start}/{end}/{lat}/{lon}/json'
        ok = False
        for attempt in range(4):
            try:
                data = json.loads(urllib.request.urlopen(url, timeout=45).read().decode())
                series = {r['date']: r['mrms_precip_in'] for r in data['data'] if r.get('mrms_precip_in') is not None}
                result[key][ykey] = series
                ok = True
                break
            except Exception as e:
                print(f'  retry {key} {year}: {e}', file=sys.stderr)
                time.sleep(5)
        if not ok:
            result[key][ykey] = {}
        done += 1
        if done % 20 == 0:
            with open('basin_grid_mrms.json', 'w') as f:
                json.dump(result, f)
            elapsed = time.time() - start_time
            rate = done / elapsed
            remaining = (total_calls - done) / rate if rate > 0 else 0
            print(f'{done}/{total_calls} done, ~{remaining/60:.1f} min remaining', file=sys.stderr)
        time.sleep(DELAY)

with open('basin_grid_mrms.json', 'w') as f:
    json.dump(result, f)
print('DONE', done, '/', total_calls, file=sys.stderr)
