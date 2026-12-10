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

def load_daily_precip(path):
    out = {}
    with open(path, encoding='utf-8') as f:
        header = next(f).rstrip('\n').split(',')
        pi = header.index('precip_in')
        for line in f:
            parts = line.rstrip('\n').split(',')
            if len(parts) <= pi or parts[pi] in ('None', ''):
                continue
            try:
                out[datetime.date.fromisoformat(parts[1])] = float(parts[pi])
            except ValueError:
                pass
    return out

mlb = load_daily_precip('mlb_daily_correct.csv')
vrb = load_daily_precip('vrb_daily.csv')
xmr = load_daily_precip('xmr_daily.csv')
sfb = load_daily_precip('sfb_daily.csv')
basin_mean = {}
for d in set(mlb) | set(vrb) | set(xmr):
    vals = [s[d] for s in (mlb, vrb, xmr) if d in s]
    if vals:
        basin_mean[d] = sum(vals) / len(vals)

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

# --- Approach 1: current production approach (separate regression per horizon k, flat window sums) ---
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

def fit_ahead_flat(series, dates, k):
    X, Y = [], []
    for d in dates:
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        target = series.get(d + datetime.timedelta(days=k))
        rb, frb = trailing_sum(basin_mean, d), future_sum(basin_mean, d, k)
        rl, frl = trailing_sum(sfb, d), future_sum(sfb, d, k)
        if None in (v, v1, target, rb, frb, rl, frl): continue
        X.append([v, v - v1, rb, frb, rl, frl]); Y.append(target)
    return fit_ols(X, Y), len(X)

def predict_flat(beta, series, d, k):
    v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
    rb, frb = trailing_sum(basin_mean, d), future_sum(basin_mean, d, k)
    rl, frl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (v, v1, rb, frb, rl, frl): return None
    xs = [v, v - v1, rb, frb, rl, frl]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

# --- Approach 2: single-step recursive model, iterated day by day ---
def fit_recursive_step(series, dates):
    X, Y = [], []
    for d in dates:
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        target = series.get(d + datetime.timedelta(days=1))
        rb = basin_mean.get(d)
        rl = sfb.get(d)
        if None in (v, v1, target, rb, rl): continue
        X.append([v, v - v1, rb, rl]); Y.append(target)
    return fit_ols(X, Y), len(X)

def iterate_recursive(beta, series, d0, k, rain_source_basin, rain_source_local):
    """Steps the single-day model forward k times from day d0, using provided (possibly
    future/forecast) daily rain sources."""
    v = series.get(d0)
    v1 = series.get(d0 - datetime.timedelta(days=1))
    if v is None or v1 is None:
        return None
    cur_v, cur_v1 = v, v1
    d = d0
    for step in range(k):
        rb = rain_source_basin(d)
        rl = rain_source_local(d)
        if rb is None or rl is None:
            return None
        nxt = beta[0] + beta[1] * cur_v + beta[2] * (cur_v - cur_v1) + beta[3] * rb + beta[4] * rl
        cur_v1 = cur_v
        cur_v = nxt
        d = d + datetime.timedelta(days=1)
    return cur_v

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

print('=== Approach 1: flat per-horizon regression (current production) ===')
misses1 = []
for date_str, label, win in events:
    peak_date = peak_dates[label]
    issue_date = peak_date - datetime.timedelta(days=K)
    train = [d for d in all_dates if d.year != peak_date.year]
    beta_h, _ = fit_ahead_flat(harney, train, K)
    beta_m, _ = fit_ahead_flat(monroe, train, K)
    h = predict_flat(beta_h, harney, issue_date, K)
    m = predict_flat(beta_m, monroe, issue_date, K)
    if h is None or m is None:
        print(f'  {label:<18} missing data'); continue
    pred = jesup_translate(h, m)
    miss = jesup[peak_date] - pred
    misses1.append((label, miss))
    print(f'  {label:<18} actual={jesup[peak_date]:.2f}  pred={pred:.2f}  miss={miss:+.2f}')
print(f'  mean|miss| = {sum(abs(m) for _,m in misses1)/len(misses1):.3f}')

beta_h, _ = fit_ahead_flat(harney, train_dates, K)
beta_m, _ = fit_ahead_flat(monroe, train_dates, K)
errs = []
for d in test2022:
    actual = jesup.get(d + datetime.timedelta(days=K))
    if actual is None: continue
    h = predict_flat(beta_h, harney, d, K); m = predict_flat(beta_m, monroe, d, K)
    if h is None or m is None: continue
    errs.append(actual - jesup_translate(h, m))
print(f'  general 2022 RMSE = {(sum(e*e for e in errs)/len(errs))**0.5:.3f}  n={len(errs)}')
print()

print('=== Approach 2: recursive single-step model (ODE-like), iterated k times with ACTUAL daily rain ===')
misses2 = []
for date_str, label, win in events:
    peak_date = peak_dates[label]
    issue_date = peak_date - datetime.timedelta(days=K)
    train = [d for d in all_dates if d.year != peak_date.year]
    beta_h, _ = fit_recursive_step(harney, train)
    beta_m, _ = fit_recursive_step(monroe, train)
    h = iterate_recursive(beta_h, harney, issue_date, K, lambda d: basin_mean.get(d), lambda d: sfb.get(d))
    m = iterate_recursive(beta_m, monroe, issue_date, K, lambda d: basin_mean.get(d), lambda d: sfb.get(d))
    if h is None or m is None:
        print(f'  {label:<18} missing data'); continue
    pred = jesup_translate(h, m)
    miss = jesup[peak_date] - pred
    misses2.append((label, miss))
    print(f'  {label:<18} actual={jesup[peak_date]:.2f}  pred={pred:.2f}  miss={miss:+.2f}')
print(f'  mean|miss| = {sum(abs(m) for _,m in misses2)/len(misses2):.3f}')

beta_h, _ = fit_recursive_step(harney, train_dates)
beta_m, _ = fit_recursive_step(monroe, train_dates)
errs = []
for d in test2022:
    actual = jesup.get(d + datetime.timedelta(days=K))
    if actual is None: continue
    h = iterate_recursive(beta_h, harney, d, K, lambda dd: basin_mean.get(dd), lambda dd: sfb.get(dd))
    m = iterate_recursive(beta_m, monroe, d, K, lambda dd: basin_mean.get(dd), lambda dd: sfb.get(dd))
    if h is None or m is None: continue
    errs.append(actual - jesup_translate(h, m))
print(f'  general 2022 RMSE = {(sum(e*e for e in errs)/len(errs))**0.5:.3f}  n={len(errs)}')
