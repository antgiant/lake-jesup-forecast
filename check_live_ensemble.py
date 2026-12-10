import json
d = json.load(open('fan_chart_data.json'))
print('generated_at:', d.get('generated_at'))
print()
print('NWS points (with percentiles):')
for p in d['points']:
    if p['source'] == 'nws':
        print(f"  day {p['days_ahead']:.2f}  p05={p.get('p05')}  p25={p.get('p25')}  median={p['median']:.3f}  p75={p.get('p75')}  p95={p.get('p95')}")
print()
print('Personal 2.0 points:')
for p in d['points_p2_full']:
    print(f"  day {p['days_ahead']:.2f}  median={p['median']:.3f}")
