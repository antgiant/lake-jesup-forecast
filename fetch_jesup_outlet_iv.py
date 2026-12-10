import urllib.request, datetime, time, sys

SITE = '02234435'
START = datetime.date(2007, 10, 1)
END = datetime.date(2025, 11, 20)

TZ_OFFSETS = {'EST': -5, 'EDT': -4}

def fetch_year(start, end):
    url = ('https://waterservices.usgs.gov/nwis/iv/?sites={}&parameterCd=00060,00065'
           '&startDT={}&endDT={}&format=rdb').format(SITE, start.isoformat(), end.isoformat())
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read().decode()
        except Exception as e:
            print('  retry', attempt, e, file=sys.stderr)
            time.sleep(3)
    raise RuntimeError('failed to fetch ' + url)

records = {}
cur = START
while cur <= END:
    chunk_end = min(datetime.date(cur.year, 12, 31), END)
    print('fetching', cur, 'to', chunk_end, file=sys.stderr)
    text = fetch_year(cur, chunk_end)
    n_before = len(records)
    for line in text.splitlines():
        if not line or line.startswith('#'):
            continue
        parts = line.split('\t')
        if parts[0] in ('agency_cd',) or parts[1] == '15s':
            continue
        if len(parts) < 7:
            continue
        _, _, dt_str, tz, q_val, q_cd, gh_val, gh_cd = (parts + [''] * 8)[:8]
        if tz not in TZ_OFFSETS:
            continue
        try:
            naive = datetime.datetime.strptime(dt_str, '%Y-%m-%d %H:%M')
        except ValueError:
            continue
        utc = naive - datetime.timedelta(hours=TZ_OFFSETS[tz])
        utc = utc.replace(tzinfo=datetime.timezone.utc)
        q = float(q_val) if q_val not in ('', 'Ice', 'Eqp') else None
        gh = float(gh_val) if gh_val not in ('', 'Ice', 'Eqp') else None
        if gh is None and q is None:
            continue
        records[utc] = (q, gh)
    print('  total records so far:', len(records), '(+{})'.format(len(records) - n_before), file=sys.stderr)
    cur = datetime.date(cur.year + 1, 1, 1)

print('DONE', len(records), file=sys.stderr)

with open('lake_jesup_outlet_iv.csv', 'w') as f:
    f.write('timestamp_utc,discharge_cfs,gage_height_ft\n')
    for dt in sorted(records):
        q, gh = records[dt]
        f.write('{},{},{}\n'.format(dt.isoformat(), '' if q is None else q, '' if gh is None else gh))
print('wrote lake_jesup_outlet_iv.csv', file=sys.stderr)
