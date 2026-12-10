import json

data = json.load(open('fan_chart_data.json'))
points = [p for p in data['points'] if p['source'] in ('observed', 'nws')]
storm_peaks = data['storm_peaks']

vals = [p['median'] for p in points] + [p[k] for p in points if 'p05' in p for k in ('p05', 'p95')]
raw_min, raw_max = min(vals), max(vals)
pad = (raw_max - raw_min) * 0.15 or 0.5
nat_min, nat_max = raw_min - pad, raw_max + pad
nat_span = nat_max - nat_min
print(f'natural data range: [{raw_min:.3f}, {raw_max:.3f}]  padded: [{nat_min:.3f}, {nat_max:.3f}]  span={nat_span:.3f}')
print('storm peaks:', [(sp['label'], sp['value']) for sp in storm_peaks])
print()

for cap in (0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.75, 1.0):
    y_min, y_max = nat_min, nat_max
    below = [sp['value'] for sp in storm_peaks if y_min - cap <= sp['value'] < y_min]
    above = [sp['value'] for sp in storm_peaks if y_max < sp['value'] <= y_max + cap]
    if below: y_min = min(below) - 0.15
    if above: y_max = max(above) + 0.15
    final_span = y_max - y_min
    ratio = nat_span / final_span
    included = [sp['label'] for sp in storm_peaks if y_min <= sp['value'] <= y_max]
    print(f'cap={cap:.2f}ft  final=[{y_min:.2f},{y_max:.2f}] span={final_span:.2f}  '
          f'data-occupies={ratio*100:.0f}%  includes={included}')
