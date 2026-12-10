import datetime, json

def load_dv_simple(path, col_idx=3):
    out = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or not line.strip(): continue
            parts = line.rstrip('\n').split('\t')
            if parts[0] == 'agency_cd' or parts[1] == '15s': continue
            date, val = parts[2], parts[col_idx]
            if val == '': continue
            try: out[datetime.date.fromisoformat(date)] = float(val)
            except ValueError: pass
    return out

mayport_raw = json.load(open('mayport_surge_full.json'))
mayport_surge = {datetime.date.fromisoformat(k): v for k, v in mayport_raw.items()}

import csv
harney = {}
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        if row['harney_gage_height_ft']:
            harney[datetime.date.fromisoformat(row['date'])] = float(row['harney_gage_height_ft'])

gauges = {
    'Jacksonville (~mi 25)': 'jax_dv.rdb',
    'Buffalo Bluff (~mi 85)': 'buffalo_bluff_dv.rdb',
    'Astor (~mi 125)': 'astor_dv.rdb',
    'DeLand (~mi 150)': 'deland_dv.rdb',
    'Monroe (~mi 170)': 'monroe_dv.rdb',
}

def detrend_highpass(series, window=14):
    """Subtract trailing mean to strip the slow rainfall-driven baseline,
    leaving the faster tidal/surge-like fluctuation."""
    dates = sorted(series)
    out = {}
    for i, d in enumerate(dates):
        vals = [series[dates[j]] for j in range(max(0, i - window), i) if dates[j] in series]
        if len(vals) < window // 2: continue
        out[d] = series[d] - sum(vals) / len(vals)
    return out

def correlation(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0: return 0.0, 0.0
    r = sxy / (sxx * syy) ** 0.5
    slope = sxy / sxx
    return r, slope

print(f'Mayport surge days available: {len(mayport_surge)}\n')
print(f'{"Gauge":<24}{"best_lag(d)":>12}{"r":>8}{"slope":>8}{"n":>8}')
for label, path in list(gauges.items()) + [('Harney (~mi 185)', None)]:
    raw = load_dv_simple(path) if path else harney
    detr = detrend_highpass(raw)
    best = (None, 0.0, 0.0, 0)
    for lag in range(0, 11):
        xs, ys = [], []
        for d, sv in mayport_surge.items():
            target = d + datetime.timedelta(days=lag)
            gv = detr.get(target)
            if gv is None: continue
            xs.append(sv); ys.append(gv)
        if len(xs) < 100: continue
        r, slope = correlation(xs, ys)
        if abs(r) > abs(best[1]):
            best = (lag, r, slope, len(xs))
    print(f'{label:<24}{best[0]!s:>12}{best[1]:>8.3f}{best[2]:>8.3f}{best[3]:>8}')
