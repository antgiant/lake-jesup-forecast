import urllib.request, json, time, datetime

POINTS = {
    'BlueCypress': (27.75, -80.75), 'Fellsmere': (27.77, -80.60), 'VeroBeach': (27.6556, -80.4178),
    'Melbourne': (28.1028, -80.6450), 'LakeWashington': (28.12, -80.70),
    'CapeCanaveral': (28.4675, -80.5469), 'Geneva': (28.73, -81.08),
}

events = [
    ('1998-03-10', 10), ('1999-11-02', 10), ('2002-09-06', 10), ('2008-09-01', 10),
    ('2017-09-23', 10), ('2022-10-07', 10), ('2022-11-10', 4), ('2024-10-19', 10),
]
windows = []
for date_str, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    start = anchor - datetime.timedelta(days=win + 20)
    end = anchor + datetime.timedelta(days=win + 2)
    windows.append((start, end))
# plus full 2022 for the general RMSE check
windows.append((datetime.date(2021, 12, 1), datetime.date(2023, 1, 5)))

result = {}
for name, (lat, lon) in POINTS.items():
    merged = {}
    for start, end in windows:
        url = f'https://mesonet.agron.iastate.edu/iemre/multiday/{start}/{end}/{lat}/{lon}/json'
        for attempt in range(4):
            try:
                data = json.loads(urllib.request.urlopen(url, timeout=30).read().decode())
                for row in data['data']:
                    if row.get('mrms_precip_in') is not None:
                        merged[row['date']] = row['mrms_precip_in']
                break
            except Exception as e:
                print(name, start, end, 'retry', e)
                time.sleep(4)
        time.sleep(0.5)
    result[name] = merged
    print(name, 'collected', len(merged), 'days with data')

with open('mrms_windows.json', 'w') as f:
    json.dump(result, f)
print('wrote mrms_windows.json')
