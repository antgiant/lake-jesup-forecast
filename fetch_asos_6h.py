"""
Fetch and dedup raw ASOS precipitation reports into clean 6-hourly totals, for Personal 2.0.

Dedup rule (verified in Phase 0 against the known Hurricane Milton/Melbourne total): ASOS
stations report `p01i` as a ROLLING accumulation over the preceding ~60 minutes at each
observation time, not an incremental delta since the last report. During active rain, extra
SPECI (special) reports fire between the routine ~:53 reports, each showing a growing partial
look at the SAME hour's accumulation - summing them (as a naive "sum every report" approach
would) hugely overcounts. The correct dedup is: take the MAX p01i value reported within each
calendar hour (robust to any non-monotonicity), then sum those de-duped hourly values into
6-hour bins. This reproduces Melbourne's known Milton total (3.06 in vs ~3.25 in previously used
throughout this project - within ~6%, consistent with UTC/local day-boundary splitting).
"""
import urllib.request, datetime, time, json

def fetch_station_6h_rain(station, start_date, end_date):
    url = (f'https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?station={station}&data=p01i'
           f'&year1={start_date.year}&month1={start_date.month}&day1={start_date.day}'
           f'&year2={end_date.year}&month2={end_date.month}&day2={end_date.day}'
           f'&tz=UTC&format=onlycomma&latlon=no&elev=no&missing=empty&trace=0.0001&direct=no'
           f'&report_type=3&report_type=4')
    for attempt in range(5):
        try:
            text = urllib.request.urlopen(url, timeout=60).read().decode()
            break
        except Exception as e:
            print(f'  {station} retry ({e})')
            time.sleep(5 * (attempt + 1))
    else:
        raise RuntimeError(f'failed to fetch {station} after 5 attempts')

    hourly = {}
    for line in text.splitlines()[1:]:
        parts = line.split(',')
        if len(parts) != 3 or parts[2] == '':
            continue
        try:
            dt = datetime.datetime.strptime(parts[1], '%Y-%m-%d %H:%M')
            v = float(parts[2])
        except ValueError:
            continue
        hour_key = dt.replace(minute=0, second=0)
        hourly[hour_key] = max(hourly.get(hour_key, 0.0), v)

    sixhour = {}
    for hk, v in hourly.items():
        bin6 = hk.replace(hour=(hk.hour // 6) * 6)
        sixhour[bin6] = sixhour.get(bin6, 0.0) + v
    return sixhour


if __name__ == '__main__':
    # Same station set as Personal 1.0 (upper-basin: MLB/VRB/XMR; local: SFB), full 2008-2026
    # history (USGS iv data - the river-gauge backbone - only goes back that far anyway, so no
    # benefit to pulling rain further back than that for Personal 2.0's calibration).
    stations = ['MLB', 'VRB', 'XMR', 'SFB']
    start = datetime.date(2008, 1, 1)
    end = datetime.date.today()
    for station in stations:
        print(f'Fetching {station} 2008-2026 ASOS, deduping to 6-hour bins...')
        data = fetch_station_6h_rain(station, start, end)
        out = {dt.isoformat(): round(v, 3) for dt, v in sorted(data.items())}
        json.dump(out, open(f'{station.lower()}_6h.json', 'w'))
        print(f'  wrote {station.lower()}_6h.json, {len(out)} bins, total {sum(out.values()):.1f} in')
        time.sleep(1.5)
