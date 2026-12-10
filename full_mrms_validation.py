import csv, datetime, json

def load_dv_simple(path, col_idx=3):
    out = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or not line.strip(): continue
            parts = line.rstrip('\n').split('\t')
            if parts[0] == 'agency_cd' or parts[1] == '15s': continue
            date, val = parts[2], parts[col_idx]
            if val == '': continue
            out[datetime.date.fromisoformat(date)] = float(val)
    return out

jesup, harney = {}, {}
with open('jesup_harney_merged.csv', newline='') as f:
    r = csv.DictReader(f)
    for row in r:
        d = datetime.date.fromisoformat(row['date'])
        jesup[d] = float(row['jesup_water_level_ft'])
        if row['harney_gage_height_ft']:
            harney[d] = float(row['harney_gage_height_ft'])
monroe = load_dv_simple('monroe_dv.rdb')
all_dates = sorted(jesup)

raw = json.load(open('basin_grid_mrms.json'))
per_point = {}
for key, years in raw.items():
    series = {}
    for ykey, days in years.items():
        for dstr, v in days.items():
            series[datetime.date.fromisoformat(dstr)] = v
    per_point[key] = series

print('grid points:', len(per_point))
for k, s in per_point.items():
    print(' ', k, len(s), 'days')

basin_mrms = {}
for d in set().union(*per_point.values()):
    vals = [s[d] for s in per_point.values() if d in s]
    if vals:
        basin_mrms[d] = sum(vals) / len(vals)
print('combined basin-average days:', len(basin_mrms))
print('date range:', min(basin_mrms), 'to', max(basin_mrms))

def trailing_sum(rain, d, days=14):
    total, any_data = 0.0, False
    for k in range(days):
        v = rain.get(d - datetime.timedelta(days=k))
        if v is not None: total += v; any_data = True
    return total if any_data else None

def future_sum(rain, d, k):
    total, any_data = 0.0, False
    for i in range(1, k + 1):
        v = rain.get(d + datetime.timedelta(days=i))
        if v is not None: total += v; any_data = True
    return total if any_data else None

def solve_linear(A, b):
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        if abs(pv) < 1e-12: continue
        for j in range(col, n + 1): M[col][j] /= pv
        for r2 in range(n):
            if r2 != col:
                factor = M[r2][col]
                for j in range(col, n + 1): M[r2][j] -= factor * M[col][j]
    return [M[i][n] for i in range(n)]

def fit_ahead(series, rain, dates, k):
    X, Y = [], []
    for d in dates:
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        target = series.get(d + datetime.timedelta(days=k))
        tr = trailing_sum(rain, d)
        fr = future_sum(rain, d, k)
        if None in (v, v1, target, tr, fr):
            continue
        X.append([v, v - v1, tr, fr]); Y.append(target)
    if not X:
        return None, 0
    ncol = len(X[0]) + 1
    ATA = [[0.0] * ncol for _ in range(ncol)]
    ATb = [0.0] * ncol
    for xs, y in zip(X, Y):
        row = [1.0] + xs
        for i in range(ncol):
            ATb[i] += row[i] * y
            for j_ in range(ncol): ATA[i][j_] += row[i] * row[j_]
    return solve_linear(ATA, ATb), len(X)

def predict_ahead(beta, series, rain, d, k):
    v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
    tr = trailing_sum(rain, d)
    fr = future_sum(rain, d, k)
    if None in (v, v1, tr, fr):
        return None
    xs = [v, v - v1, tr, fr]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

events = [
    ('1998-03-10', 'Winter/El Nino', 10),
    ('1999-11-02', 'Irene aftermath', 10),
    ('2002-09-06', 'Sept 2002 system', 10),
    ('2008-09-01', 'TS Fay', 10),
    ('2017-09-23', 'Irma', 10),
    ('2022-10-07', 'Ian', 10),
    ('2022-11-10', 'Nicole', 4),
    ('2024-10-19', 'Milton', 10),
]
K = 9
peak_dates = {}
for date_str, label, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in jesup if abs((d - anchor).days) <= win]
    peak_dates[label] = max(window, key=lambda d: jesup[d])

train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

print()
print('=== rain source: basin-grid MRMS (21-point systematic average over the real USGS drainage basin) ===')
misses = []
for date_str, label, win in events:
    peak_date = peak_dates[label]
    issue_date = peak_date - datetime.timedelta(days=K)
    train = [d for d in all_dates if d.year != peak_date.year]
    beta_h, nh = fit_ahead(harney, basin_mrms, train, K)
    beta_m, nm = fit_ahead(monroe, basin_mrms, train, K)
    if beta_h is None or beta_m is None:
        print(f'  {label:<18} missing data (n_train h={nh} m={nm})')
        continue
    h = predict_ahead(beta_h, harney, basin_mrms, issue_date, K)
    m = predict_ahead(beta_m, monroe, basin_mrms, issue_date, K)
    if h is None or m is None:
        print(f'  {label:<18} missing data at issue date')
        continue
    pred = jesup_translate(h, m)
    miss = jesup[peak_date] - pred
    misses.append((label, miss))
    print(f'  {label:<18} actual={jesup[peak_date]:.2f}  pred={pred:.2f}  miss={miss:+.2f}  (n_train h={nh} m={nm})')
mean_abs = sum(abs(m) for _, m in misses) / len(misses)
print(f'  mean|miss| = {mean_abs:.3f}  (n events = {len(misses)})')

print()
beta_h, nh = fit_ahead(harney, basin_mrms, train_dates, K)
beta_m, nm = fit_ahead(monroe, basin_mrms, train_dates, K)
print(f'general-fit training rows: harney={nh}  monroe={nm}')
errs = []
for d in test2022:
    actual = jesup.get(d + datetime.timedelta(days=K))
    if actual is None: continue
    h = predict_ahead(beta_h, harney, basin_mrms, d, K)
    m = predict_ahead(beta_m, monroe, basin_mrms, d, K)
    if h is None or m is None: continue
    errs.append(actual - jesup_translate(h, m))
if errs:
    rmse = (sum(e*e for e in errs)/len(errs))**0.5
    print(f'general 2022 RMSE = {rmse:.3f}  n={len(errs)}')
else:
    print('no overlapping 2022 test data available')
