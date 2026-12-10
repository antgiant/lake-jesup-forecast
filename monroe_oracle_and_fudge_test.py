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
wekiva = load_dv_simple('wekiva_dv.rdb')
wekiva_q = load_dv_simple('wekiva_dv.rdb')  # discharge, col 3 if present; reuse gage height file structure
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

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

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

# ============ TEST 1: does a perfect (oracle) future-Monroe value help predict Harney? ============
def featset_basic(d, k):
    rb, frb = trailing_sum(basin_mean, d), future_sum(basin_mean, d, k)
    rl, frl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (rb, frb, rl, frl): return None
    return [rb, frb, rl, frl]

def fit_harney(dates, k, use_monroe_oracle):
    X, Y = [], []
    for d in dates:
        v, v1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
        target = harney.get(d + datetime.timedelta(days=k))
        f = featset_basic(d, k)
        if v is None or v1 is None or target is None or f is None: continue
        xs = [v, v - v1] + f
        if use_monroe_oracle:
            m_future = monroe.get(d + datetime.timedelta(days=k))
            if m_future is None: continue
            xs.append(m_future)
        X.append(xs); Y.append(target)
    return fit_ols(X, Y)

def predict_harney(beta, d, k, use_monroe_oracle):
    v, v1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    f = featset_basic(d, k)
    if v is None or v1 is None or f is None: return None
    xs = [v, v - v1] + f
    if use_monroe_oracle:
        m_future = monroe.get(d + datetime.timedelta(days=k))
        if m_future is None: return None
        xs.append(m_future)
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

print('=== TEST 1: does a perfect future-Monroe oracle improve HARNEY\'s own k=9 forecast? ===')
train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]
for use_oracle in (False, True):
    beta = fit_harney(train_dates, K, use_oracle)
    errs = []
    for d in test2022:
        actual = harney.get(d + datetime.timedelta(days=K))
        pred = predict_harney(beta, d, K, use_oracle)
        if actual is None or pred is None: continue
        errs.append(actual - pred)
    rmse = (sum(e*e for e in errs)/len(errs))**0.5
    tag = 'WITH oracle future-Monroe' if use_oracle else 'without Monroe (current)'
    print(f'  {tag:<30} general 2022 RMSE={rmse:.3f} ft  n={len(errs)}')

    storm_errs = []
    for date_str, label, win in events:
        peak_date = peak_dates[label]
        issue_date = peak_date - datetime.timedelta(days=K)
        train = [d for d in all_dates if d.year != peak_date.year]
        beta_s = fit_harney(train, K, use_oracle)
        pred = predict_harney(beta_s, issue_date, K, use_oracle)
        if pred is None: continue
        storm_errs.append((label, harney[peak_date] - pred))
    print('   storm misses:', ', '.join(f'{l}={e:+.2f}' for l, e in storm_errs))
print()

# ============ TEST 2: does the current model's |miss| correlate with "extrapolation distance"? ============
print('=== TEST 2: does |miss| correlate with how extreme the precursor signals are? ===')
# Use trailing 14-day local (Sanford) rain and trailing Wekiva discharge spike as the two
# most physically load-bearing "how extreme is this event" diagnostics, at the forecast issue date.
all_local_rain_vals = [v for v in sfb.values()]
local_mean, local_sd = sum(all_local_rain_vals)/len(all_local_rain_vals), None
import statistics
local_sd = statistics.pstdev(all_local_rain_vals)

wekiva_disch = load_dv_simple('wekiva_dv.rdb')  # NOTE: this is gage height unless discharge col differs

# current production misses (from earlier backtest, hardcoded from this session's results)
current_misses = {
    'Sept 2002 system': 0.49, 'TS Fay': -0.14, 'Irma': 0.07, 'Ian': 0.03, 'Nicole': -0.55, 'Milton': 1.65,
}
print(f'{"event":<18}{"|miss|":>8}{"trail_local_rain":>18}{"trail_basin_rain":>18}')
rows = []
for date_str, label, win in events:
    peak_date = peak_dates[label]
    issue_date = peak_date - datetime.timedelta(days=K)
    tl = trailing_sum(sfb, issue_date)
    tb = trailing_sum(basin_mean, issue_date)
    rows.append((label, abs(current_misses[label]), tl, tb))
    print(f'{label:<18}{abs(current_misses[label]):>8.2f}{tl:>18.2f}{tb:>18.2f}')

def corr(xs, ys):
    n = len(xs)
    mx, my = sum(xs)/n, sum(ys)/n
    sxy = sum((x-mx)*(y-my) for x,y in zip(xs,ys))
    sxx = sum((x-mx)**2 for x in xs); syy = sum((y-my)**2 for y in ys)
    return sxy/(sxx*syy)**0.5 if sxx>0 and syy>0 else 0.0

misses = [r[1] for r in rows]
locals_ = [r[2] for r in rows]
basins = [r[3] for r in rows]
print(f'\ncorr(|miss|, trailing local rain)  = {corr(misses, locals_):+.2f}  (n=6, very low power)')
print(f'corr(|miss|, trailing basin rain)  = {corr(misses, basins):+.2f}  (n=6, very low power)')
