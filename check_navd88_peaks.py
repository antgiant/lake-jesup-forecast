import urllib.request, json, datetime
import data_store as ds

STORMS = [
    ('2017-09-23', 'Irma 2017'),
    ('2022-10-07', 'Ian 2022'),
    ('2022-11-10', 'Nicole 2022'),
    ('2024-10-19', 'Milton 2024'),
]
LKJF1_NATIVE_CRESTS = {'Irma 2017': 7.85, 'Ian 2022': 9.85, 'Nicole 2022': 7.53, 'Milton 2024': 7.79}
PROJECT_SJRWMD_PEAKS = {'Irma 2017': 7.00, 'Ian 2022': 8.74, 'Nicole 2022': 6.63, 'Milton 2024': 6.75}

def navd88_peak(site, date_str):
    target = datetime.datetime.strptime(date_str, '%Y-%m-%d')
    start = (target - datetime.timedelta(days=3)).strftime('%Y-%m-%d')
    end = (target + datetime.timedelta(days=4)).strftime('%Y-%m-%d')
    url = f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd=63160&startDT={start}&endDT={end}&format=json'
    def _raw():
        return json.loads(ds._fetch_url(url, timeout=30, headers={'User-Agent': 'jesup-crest-model research'}).decode())
    try:
        data = ds.cached_blob(f'navd88_peak_{site}_{date_str}', _raw)
    except Exception as e:
        return None, str(e)
    ts = data.get('value', {}).get('timeSeries', [])
    if not ts:
        return None, 'no 63160 series in this window'
    vals = ts[0]['values'][0]['value']
    readings = [(v['dateTime'], float(v['value'])) for v in vals if v['value'] not in (None, '', 'Ice', 'Eqp')]
    if not readings:
        return None, 'empty series'
    return max(readings, key=lambda r: r[1]), None

print(f'{"Storm":<14}{"Jesup outlet NAVD88":>20}{"Jesup outlet native":>20}{"NAVD88-native gap":>19}{"project SJRWMD":>16}{"NAVD88-SJRWMD":>15}')
for date_str, label in STORMS:
    peak, err = navd88_peak('02234435', date_str)
    if peak is None:
        print(f'{label:<14} ERROR: {err}')
        continue
    navd88_val = peak[1]
    native = LKJF1_NATIVE_CRESTS[label]
    sjrwmd = PROJECT_SJRWMD_PEAKS[label]
    print(f'{label:<14}{navd88_val:>20.2f}{native:>20.2f}{navd88_val-native:>19.2f}{sjrwmd:>16.2f}{navd88_val-sjrwmd:>15.2f}')

print()
print('--- Harney (02234000) and Monroe (02234500) NAVD88 peaks, for reference ---')
for date_str, label in STORMS:
    h, herr = navd88_peak('02234000', date_str)
    m, merr = navd88_peak('02234500', date_str)
    h_str = f'{h[1]:.2f}' if h else f'ERR:{herr}'
    m_str = f'{m[1]:.2f}' if m else f'ERR:{merr}'
    print(f'{label}: Harney NAVD88={h_str}  Monroe NAVD88={m_str}')
