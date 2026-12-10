import json
d = json.load(open('fan_chart_data.json'))
print('NWS points:')
for p in d['points']:
    if p['source'] == 'nws':
        print(f"  day {p['days_ahead']:.2f}  median {p['median']:.2f} ft  harney {p['harney']}  monroe {p['monroe']}")
print()
print('Personal 2.0 points:')
for p in d['points_p2_full']:
    print(f"  day {p['days_ahead']:.2f}  median {p['median']:.2f} ft  harney {p['harney']}  monroe {p['monroe']}")
