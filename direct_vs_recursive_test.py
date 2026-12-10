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

def wekiva_stage1_beta(k, exclude_year):
    X, Y = [], []
    for d in sorted(wek_rain):
        if d.year == exclude_year: continue
        v, v1 = wekiva.get(d), wekiva.get(d - datetime.timedelta(days=1))
        target = wekiva.get(d + datetime.timedelta(days=k))
        rw, frw = trailing_sum(wek_rain, d), future_sum(wek_rain, d, k)
        if None in (v, v1, target, rw, frw): continue
        X.append([v, v - v1, rw, frw]); Y.append(target)
    return fit_ols(X, Y)

def wekiva_forecast(beta, d, k):
    v, v1 = wekiva.get(d), wekiva.get(d - datetime.timedelta(days=1))
    rw, frw = trailing_sum(wek_rain, d), future_sum(wek_rain, d, k)
    if None in (v, v1, rw, frw): return None
    return beta[0] + beta[1]*v + beta[2]*(v-v1) + beta[3]*rw + beta[4]*frw

def featset(d, k, wek_beta):
    rb, frb = trailing_sum(basin_mean, d), future_sum(basin_mean, d, k)
    rl, frl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    wf = wekiva_forecast(wek_beta, d, k)
    if None in (rb, frb, rl, frl, wf): return None
    return [rb, frb, rl, frl, wf]

def fit_ahead(series, dates, k, wek_beta):
    X, Y = [], []
    for d in dates:
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        target = series.get(d + datetime.timedelta(days=k))
        f = featset(d, k, wek_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
    return fit_ols(X, Y)

def predict_direct(beta, series, d, k, wek_beta):
    v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
    f = featset(d, k, wek_beta)
    if v is None or v1 is None or f is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

def predict_recursive(beta1_h, beta1_m, d, K, wek_beta):
    """Chain the k=1 model forward K times, re-anchoring features to each
    simulated day. Uses REAL historical rain at each step (backtest = perfect
    rain foreknowledge, same as the direct model gets)."""
    cur_h, prev_h = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    cur_m, prev_m = monroe.get(d), monroe.get(d - datetime.timedelta(days=1))
    if None in (cur_h, prev_h, cur_m, prev_m): return None, None
    cur_date = d
    for step in range(K):
        f = featset(cur_date, 1, wek_beta)
        if f is None: return None, None
        xh = [cur_h, cur_h - prev_h] + f
        xm = [cur_m, cur_m - prev_m] + f
        next_h = beta1_h[0] + sum(b * x for b, x in zip(beta1_h[1:], xh))
        next_m = beta1_m[0] + sum(b * x for b, x in zip(beta1_m[1:], xm))
        prev_h, cur_h = cur_h, next_h
        prev_m, cur_m = cur_m, next_m
        cur_date += datetime.timedelta(days=1)
    return cur_h, cur_m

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

print(f'{"event":<18}{"actual":>8}{"direct":>8}{"direct_e":>9}{"recur":>8}{"recur_e":>9}{"best":>7}')
direct_errs, recur_errs = [], []
for date_str, label, win in events:
    peak_date = peak_dates[label]
    issue_date = peak_date - datetime.timedelta(days=K)
    train = [d for d in all_dates if d.year != peak_date.year]
    wek_beta = wekiva_stage1_beta(K, exclude_year=peak_date.year)
    wek_beta1 = wekiva_stage1_beta(1, exclude_year=peak_date.year)
    beta_h_k = fit_ahead(harney, train, K, wek_beta)
    beta_m_k = fit_ahead(monroe, train, K, wek_beta)
    beta_h_1 = fit_ahead(harney, train, 1, wek_beta1)
    beta_m_1 = fit_ahead(monroe, train, 1, wek_beta1)

    h_d = predict_direct(beta_h_k, harney, issue_date, K, wek_beta)
    m_d = predict_direct(beta_m_k, monroe, issue_date, K, wek_beta)
    pred_direct = jesup_translate(h_d, m_d) if h_d is not None and m_d is not None else None

    h_r, m_r = predict_recursive(beta_h_1, beta_m_1, issue_date, K, wek_beta1)
    pred_recur = jesup_translate(h_r, m_r) if h_r is not None and m_r is not None else None

    actual = jesup[peak_date]
    de = actual - pred_direct if pred_direct is not None else None
    re = actual - pred_recur if pred_recur is not None else None
    if de is not None: direct_errs.append(de)
    if re is not None: recur_errs.append(re)
    best = 'direct' if (de is not None and re is not None and abs(de) < abs(re)) else ('recur' if re is not None else 'direct')
    print(f'{label:<18}{actual:>8.2f}{pred_direct:>8.2f}{de:>+9.2f}{pred_recur:>8.2f}{re:>+9.2f}{best:>7}')

print(f'\ndirect mean|miss|={sum(abs(e) for e in direct_errs)/len(direct_errs):.3f}')
print(f'recur  mean|miss|={sum(abs(e) for e in recur_errs)/len(recur_errs):.3f}')

# General accuracy check (2022 held out)
train2022 = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]
wek_beta = wekiva_stage1_beta(K, exclude_year=2022)
wek_beta1 = wekiva_stage1_beta(1, exclude_year=2022)
beta_h_k = fit_ahead(harney, train2022, K, wek_beta)
beta_m_k = fit_ahead(monroe, train2022, K, wek_beta)
beta_h_1 = fit_ahead(harney, train2022, 1, wek_beta1)
beta_m_1 = fit_ahead(monroe, train2022, 1, wek_beta1)
derrs, rerrs, picked_errs = [], [], []
for d in test2022:
    actual = jesup.get(d + datetime.timedelta(days=K))
    if actual is None: continue
    h_d = predict_direct(beta_h_k, harney, d, K, wek_beta)
    m_d = predict_direct(beta_m_k, monroe, d, K, wek_beta)
    h_r, m_r = predict_recursive(beta_h_1, beta_m_1, d, K, wek_beta1)
    if h_d is None or m_d is None or h_r is None or m_r is None: continue
    pd_, pr_ = jesup_translate(h_d, m_d), jesup_translate(h_r, m_r)
    derrs.append(actual - pd_); rerrs.append(actual - pr_)
    picked_errs.append(min([actual - pd_, actual - pr_], key=abs))  # oracle best-of
print(f'\ngeneral 2022 (K={K}): direct RMSE={(sum(e*e for e in derrs)/len(derrs))**0.5:.3f}  '
      f'recur RMSE={(sum(e*e for e in rerrs)/len(rerrs))**0.5:.3f}  '
      f'oracle-best-of RMSE={(sum(e*e for e in picked_errs)/len(picked_errs))**0.5:.3f}  n={len(derrs)}')
