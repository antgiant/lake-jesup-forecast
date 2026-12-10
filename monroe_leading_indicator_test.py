import csv, datetime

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

jesup, harney = {}, {}
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        d = datetime.date.fromisoformat(row['date'])
        jesup[d] = float(row['jesup_water_level_ft'])
        if row['harney_gage_height_ft']:
            harney[d] = float(row['harney_gage_height_ft'])
monroe = load_dv_simple('monroe_dv.rdb')
all_dates = sorted(jesup)

def load_daily_precip(path):
    out = {}
    with open(path, encoding='utf-8') as f:
        header = next(f).rstrip('\n').split(',')
        pi = header.index('precip_in')
        for line in f:
            parts = line.rstrip('\n').split(',')
            if len(parts) <= pi or parts[pi] in ('None', ''): continue
            try: out[datetime.date.fromisoformat(parts[1])] = float(parts[pi])
            except ValueError: pass
    return out

mlb = load_daily_precip('mlb_daily_correct.csv')
vrb = load_daily_precip('vrb_daily.csv')
xmr = load_daily_precip('xmr_daily.csv')
sfb = load_daily_precip('sfb_daily.csv')
basin_mean = {}
for d in set(mlb) | set(vrb) | set(xmr):
    vals = [s[d] for s in (mlb, vrb, xmr) if d in s]
    if vals: basin_mean[d] = sum(vals) / len(vals)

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

def fit_ols(X, Y):
    ncol = len(X[0]) + 1
    ATA = [[0.0] * ncol for _ in range(ncol)]
    ATb = [0.0] * ncol
    for xs, y in zip(X, Y):
        row = [1.0] + xs
        for i in range(ncol):
            ATb[i] += row[i] * y
            for j in range(ncol): ATA[i][j] += row[i] * row[j]
    return solve_linear(ATA, ATb)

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

events = [
    ('2002-09-06', 'Sept 2002 system', 10), ('2008-09-01', 'TS Fay', 10),
    ('2017-09-23', 'Irma', 10), ('2022-10-07', 'Ian', 10),
    ('2022-11-10', 'Nicole', 4), ('2024-10-19', 'Milton', 10),
]
K = 9
peak_dates = {}
for date_str, label, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in jesup if abs((d - anchor).days) <= win]
    peak_dates[label] = max(window, key=lambda d: jesup[d])

def featset_basic(d, k):
    rb, frb = trailing_sum(basin_mean, d), future_sum(basin_mean, d, k)
    rl, frl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (rb, frb, rl, frl): return None
    return [rb, frb, rl, frl]

def fit_harney(dates, k, monroe_mode):
    X, Y = [], []
    for d in dates:
        v, v1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
        target = harney.get(d + datetime.timedelta(days=k))
        f = featset_basic(d, k)
        if v is None or v1 is None or target is None or f is None: continue
        xs = [v, v - v1] + f
        if monroe_mode == 'current':
            m_now, m_now1 = monroe.get(d), monroe.get(d - datetime.timedelta(days=1))
            if m_now is None or m_now1 is None: continue
            xs += [m_now, m_now - m_now1]
        X.append(xs); Y.append(target)
    return fit_ols(X, Y)

def predict_harney(beta, d, k, monroe_mode):
    v, v1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    f = featset_basic(d, k)
    if v is None or v1 is None or f is None: return None
    xs = [v, v - v1] + f
    if monroe_mode == 'current':
        m_now, m_now1 = monroe.get(d), monroe.get(d - datetime.timedelta(days=1))
        if m_now is None or m_now1 is None: return None
        xs += [m_now, m_now - m_now1]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]
print('=== Harney k=9 forecast: does TODAY\'S (known, non-oracle) Monroe level+trend help? ===')
for mode in (None, 'current'):
    beta = fit_harney(train_dates, K, mode)
    errs = []
    for d in test2022:
        actual = harney.get(d + datetime.timedelta(days=K))
        pred = predict_harney(beta, d, K, mode)
        if actual is None or pred is None: continue
        errs.append(actual - pred)
    rmse = (sum(e*e for e in errs)/len(errs))**0.5
    tag = 'with today\'s Monroe level+trend' if mode else 'without Monroe (current prod)'
    print(f'  {tag:<32} general 2022 RMSE={rmse:.3f} ft  n={len(errs)}')
    storm_errs = []
    for date_str, label, win in events:
        peak_date = peak_dates[label]
        issue_date = peak_date - datetime.timedelta(days=K)
        train = [d for d in all_dates if d.year != peak_date.year]
        beta_s = fit_harney(train, K, mode)
        pred = predict_harney(beta_s, issue_date, K, mode)
        if pred is None: continue
        storm_errs.append((label, harney[peak_date] - pred))
    print('   storm misses:', ', '.join(f'{l}={e:+.2f}' for l, e in storm_errs))
