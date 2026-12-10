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
wekiva = load_dv_simple('wekiva_dv.rdb')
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

wek_rain_raw = json.load(open('wekiva_basin_mrms.json'))
wek_rain = {datetime.date.fromisoformat(k): v for k, v in wek_rain_raw.items()}
print('Wekiva-basin rainfall: full history,', len(wek_rain), 'days,', min(wek_rain), 'to', max(wek_rain))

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

# --- Stage 1: well-calibrated Wekiva(t+k) ~ f(rainfall), fit on ALL available daily history ---
# (thousands of ordinary days, 2001-2026, not just the ~6 storm events)
all_rain_dates = sorted(wek_rain)

def fit_wekiva_ahead(k, exclude_year=None):
    X, Y = [], []
    for d in all_rain_dates:
        if exclude_year is not None and d.year == exclude_year:
            continue
        v, v1 = wekiva.get(d), wekiva.get(d - datetime.timedelta(days=1))
        target = wekiva.get(d + datetime.timedelta(days=k))
        rw = trailing_sum(wek_rain, d)
        frw = future_sum(wek_rain, d, k)
        if None in (v, v1, target, rw, frw):
            continue
        X.append([v, v - v1, rw, frw]); Y.append(target)
    return fit_ols(X, Y), len(X)

def predict_wekiva_ahead(beta, d, k):
    v, v1 = wekiva.get(d), wekiva.get(d - datetime.timedelta(days=1))
    rw = trailing_sum(wek_rain, d)
    frw = future_sum(wek_rain, d, k)
    if None in (v, v1, rw, frw):
        return None
    return beta[0] + beta[1] * v + beta[2] * (v - v1) + beta[3] * rw + beta[4] * frw

# sanity check stage-1 model quality on its own (held out 2022)
beta_test, n_test = fit_wekiva_ahead(9, exclude_year=2022)
errs = []
for d in all_rain_dates:
    if d.year != 2022: continue
    actual = wekiva.get(d + datetime.timedelta(days=9))
    if actual is None: continue
    p = predict_wekiva_ahead(beta_test, d, 9)
    if p is None: continue
    errs.append(actual - p)
if errs:
    rmse = (sum(e*e for e in errs)/len(errs))**0.5
    print(f'Stage 1 (Wekiva rain->discharge) standalone RMSE on 2022, n={len(errs)} (trained on {n_test} rows): {rmse:.1f} cfs')
print()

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

train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

# --- Stage 2: Harney/Monroe ahead models, using the STAGE-1 WEKIVA FORECAST as a single
# clean feature (instead of raw discharge+trend or raw rainfall) ---
def fit_stage2(series, dates, k, wekiva_forecast_beta):
    X, Y = [], []
    for d in dates:
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        target = series.get(d + datetime.timedelta(days=k))
        rb, frb = trailing_sum(basin_mean, d), future_sum(basin_mean, d, k)
        rl, frl = trailing_sum(sfb, d), future_sum(sfb, d, k)
        wf = predict_wekiva_ahead(wekiva_forecast_beta, d, k)
        if None in (v, v1, target, rb, frb, rl, frl, wf):
            continue
        X.append([v, v - v1, rb, frb, rl, frl, wf]); Y.append(target)
    return fit_ols(X, Y)

def predict_stage2(beta, series, d, k, wekiva_forecast_beta):
    v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
    rb, frb = trailing_sum(basin_mean, d), future_sum(basin_mean, d, k)
    rl, frl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    wf = predict_wekiva_ahead(wekiva_forecast_beta, d, k)
    if None in (v, v1, rb, frb, rl, frl, wf):
        return None
    xs = [v, v - v1, rb, frb, rl, frl, wf]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

print('=== Staged model: Harney/Monroe use the STAGE-1 WEKIVA FORECAST as input ===')
misses = []
for date_str, label, win in events:
    peak_date = peak_dates[label]
    issue_date = peak_date - datetime.timedelta(days=K)
    train = [d for d in all_dates if d.year != peak_date.year]
    wek_beta, _ = fit_wekiva_ahead(K, exclude_year=peak_date.year)
    beta_h = fit_stage2(harney, train, K, wek_beta)
    beta_m = fit_stage2(monroe, train, K, wek_beta)
    h = predict_stage2(beta_h, harney, issue_date, K, wek_beta)
    m = predict_stage2(beta_m, monroe, issue_date, K, wek_beta)
    if h is None or m is None:
        print(f'  {label:<18} missing'); continue
    pred = jesup_translate(h, m)
    miss = jesup[peak_date] - pred
    misses.append((label, miss))
    print(f'  {label:<18} miss={miss:+.2f}')
print(f'  mean|miss| = {sum(abs(m) for _,m in misses)/len(misses):.3f}')

wek_beta, _ = fit_wekiva_ahead(K, exclude_year=2022)
beta_h = fit_stage2(harney, train_dates, K, wek_beta)
beta_m = fit_stage2(monroe, train_dates, K, wek_beta)
errs = []
for d in test2022:
    actual = jesup.get(d + datetime.timedelta(days=K))
    if actual is None: continue
    h = predict_stage2(beta_h, harney, d, K, wek_beta)
    m = predict_stage2(beta_m, monroe, d, K, wek_beta)
    if h is None or m is None: continue
    errs.append(actual - jesup_translate(h, m))
if errs:
    print(f'  general 2022 RMSE = {(sum(e*e for e in errs)/len(errs))**0.5:.3f}  n={len(errs)}')
