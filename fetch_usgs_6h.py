"""
Fetch USGS instantaneous (iv) gage height / discharge for Harney, Monroe, and Wekiva, aggregated
to 6-hour means (UTC-aligned), for Personal 2.0. The iv archive only goes back to ~2008 for these
sites (vs 1996 for the daily-values service Personal 1.0 uses) - confirmed directly against the
API before this script was written. Chunked into 5-year windows per site (an 18-year single
request is too large/slow to be reliable in one call; a 5-year test request took 85s for ~4.7MB).

Uses the JSON (WaterML) output instead of the legacy RDB format specifically for its timestamps:
RDB gives local time + a separate tz_cd column ('EST'/'EDT') that earlier code here ignored,
silently mixing local-time-keyed river data with UTC-keyed surge/rain data - up to a 5-hour
misalignment against a 6-hour bin width. JSON's dateTime field embeds the UTC offset directly
(e.g. '2022-06-01T00:00:00.000-04:00'), parseable unambiguously with no lookup table.
"""
import urllib.request, datetime, time, json

def fetch_iv_chunk_json(site, parm, start, end):
    url = (f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd={parm}'
           f'&startDT={start}&endDT={end}&format=json')
    for attempt in range(6):
        try:
            return json.loads(urllib.request.urlopen(url, timeout=180).read().decode())
        except Exception as e:
            print(f'  {site} {start}..{end} retry ({e})')
            time.sleep(8)
    raise RuntimeError(f'failed to fetch {site} {start}..{end} after 6 attempts')

def fetch_site_6h(site, parm='00065', start_year=2008, chunk_years=1):
    this_year = datetime.date.today().year
    readings = {}  # UTC datetime (naive, tzinfo stripped after conversion) -> value
    year = start_year
    while year <= this_year:
        chunk_end_year = min(year + chunk_years - 1, this_year)
        start = f'{year}-01-01'
        end = f'{chunk_end_year}-12-31'
        data = fetch_iv_chunk_json(site, parm, start, end)
        n = 0
        series = data.get('value', {}).get('timeSeries', [])
        for ts in series:
            for row in ts.get('values', [{}])[0].get('value', []):
                v = row.get('value')
                if v in (None, '', 'Ice', 'Eqp'):
                    continue
                try:
                    dt_local = datetime.datetime.fromisoformat(row['dateTime'])
                    dt_utc = dt_local.astimezone(datetime.timezone.utc).replace(tzinfo=None)
                    val = float(v)
                except (ValueError, KeyError):
                    continue
                readings[dt_utc] = val
                n += 1
        print(f'  {site} {start}..{end}: {n} readings, total so far {len(readings)}')
        year = chunk_end_year + 1
        time.sleep(1.5)

    # aggregate to 6-hour MEAN (a level, not an accumulation - unlike rain, we average not sum)
    bins = {}
    for dt, v in readings.items():
        bin6 = dt.replace(hour=(dt.hour // 6) * 6, minute=0, second=0, microsecond=0)
        bins.setdefault(bin6, []).append(v)
    return {dt.isoformat(): round(sum(vs) / len(vs), 3) for dt, vs in sorted(bins.items())}


if __name__ == '__main__':
    import sys
    sites = {'harney': ('02234000', '00065'), 'monroe': ('02234500', '00065'), 'wekiva': ('02235000', '00060'),
              'harney_discharge': ('02234000', '00060'), 'monroe_discharge': ('02234500', '00060')}
    if len(sys.argv) > 1:
        name = sys.argv[1]
        site, parm = sites[name]
        print(f'Fetching {name} ({site}, parm {parm}) instantaneous values, 2008-present...')
        data = fetch_site_6h(site, parm)
        json.dump(data, open(f'{name}_6h.json', 'w'))
        print(f'  wrote {name}_6h.json, {len(data)} bins')
    else:
        for name, (site, parm) in sites.items():
            print(f'Fetching {name} ({site}, parm {parm}) instantaneous values, 2008-present...')
            data = fetch_site_6h(site, parm)
            json.dump(data, open(f'{name}_6h.json', 'w'))
            print(f'  wrote {name}_6h.json, {len(data)} bins')
