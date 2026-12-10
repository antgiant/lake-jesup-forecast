"""Re-mining a rejected idea at a horizon it was never tested at. AGENTS.md documents that
feeding raw Wekiva discharge/trend directly into the Harney/Monroe regression was tried and
REJECTED - it fixed Milton but made Ian/Irma worse, attributed to overfitting with only ~7 named
storms to calibrate against at the project's standard K=9 lead. That overfitting risk should be
much smaller at SHORT lead (k=1-3), where today's actual observed Wekiva state is close to
target day and doesn't need to be extrapolated nearly as far - raw discharge should carry more
honest signal relative to noise. The staged (rain->Wekiva forecast->Harney/Monroe) approach,
currently used at every horizon, was specifically built to survive the long-horizon overfitting
problem - it may be needlessly smoothing away real short-lead signal that raw discharge would
give directly.

Tests both at k in (1,2,3,5,9) on the SAME basin+local architecture, event-miss list, and
train/test split, so the crossover point (if any) is visible directly.
"""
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

mlb, vrb, xmr, sfb = (load_daily_precip(f) for f in
                      ('mlb_daily_correct.csv', 'vrb_daily.csv', 'xmr_daily.csv', 'sfb_daily.csv'))
UPPER_BASIN = {'MLB': 0.3, 'VRB': 0.5, 'XMR': 0.2}
_per = {'MLB': mlb, 'VRB': vrb, 'XMR': xmr}
basin_rain = {}
for d in set(mlb) | set(vrb) | set(xmr):
    wsum, vsum = 0.0, 0.0
    for name, series in _per.items():
        if d in series: w = UPPER_BASIN[name]; wsum += w; vsum += w * series[d]
    if wsum > 0: basin_rain[d] = vsum / wsum

wek_rain_raw = json.load(open('wekiva_basin_mrms.json'))
wek_rain = {datetime.date.fromisoformat(k): v for k, v in wek_rain_raw.items()}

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

def fit_ols(X, Y):
    ncol = len(X[0]) + 1
    ATA = [[0.0] * ncol for _ in range(ncol)]
    ATb = [0.0] * ncol
    for xs, y in zip(X, Y):
        row = [1.0] + xs
        for i in range(ncol):
            ATb[i] += row[i] * y
            for j_ in range(ncol): ATA[i][j_] += row[i] * row[j_]
    return solve_linear(ATA, ATb)

all_rain_dates = sorted(wek_rain)

def fit_wekiva_ahead(k, exclude_year):
    X, Y = [], []
    for d in all_rain_dates:
        if d.year == exclude_year: continue
        v, v1 = wekiva.get(d), wekiva.get(d - datetime.timedelta(days=1))
        target = wekiva.get(d + datetime.timedelta(days=k))
        rw, frw = trailing_sum(wek_rain, d), future_sum(wek_rain, d, k)
        if None in (v, v1, target, rw, frw): continue
        X.append([v, v - v1, rw, frw]); Y.append(target)
    return fit_ols(X, Y)

def predict_wekiva_ahead(beta, d, k):
    v, v1 = wekiva.get(d), wekiva.get(d - datetime.timedelta(days=1))
    rw, frw = trailing_sum(wek_rain, d), future_sum(wek_rain, d, k)
    if None in (v, v1, rw, frw): return None
    return beta[0] + beta[1]*v + beta[2]*(v-v1) + beta[3]*rw + beta[4]*frw

def features(series, d, k, mode, wek_beta):
    v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
    rb, frb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    rl, frl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (v, v1, rb, frb, rl, frl): return None
    xs = [v, v - v1, rb, frb, rl, frl]
    if mode == 'staged':
        wf = predict_wekiva_ahead(wek_beta, d, k)
        if wf is None: return None
        xs.append(wf)
    elif mode == 'raw':
        wv, wv1 = wekiva.get(d), wekiva.get(d - datetime.timedelta(days=1))
        if wv is None or wv1 is None: return None
        xs += [wv, wv - wv1]
    return xs

def fit_ahead(series, dates, k, mode, wek_beta):
    X, Y = [], []
    for d in dates:
        xs = features(series, d, k, mode, wek_beta)
        target = series.get(d + datetime.timedelta(days=k))
        if xs is None or target is None: continue
        X.append(xs); Y.append(target)
    if len(X) < 50: return None
    return fit_ols(X, Y)

def predict_ahead(beta, series, d, k, mode, wek_beta):
    xs = features(series, d, k, mode, wek_beta)
    if xs is None: return None
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

events = [
    ('2002-09-06', 'Sept 2002 system', 10), ('2008-09-01', 'TS Fay', 10),
    ('2017-09-23', 'Irma', 10), ('2022-10-07', 'Ian', 10),
    ('2022-11-10', 'Nicole', 4), ('2024-10-19', 'Milton', 10),
]
peak_dates = {}
for date_str, label, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in jesup if abs((d - anchor).days) <= win]
    peak_dates[label] = max(window, key=lambda d: jesup[d])

train_dates_2022 = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

for K in (1, 2, 3, 5, 9):
    print(f'=========== K={K} ===========')
    for mode in ('staged', 'raw'):
        misses = []
        for date_str, lbl, win in events:
            peak_date = peak_dates[lbl]
            issue_date = peak_date - datetime.timedelta(days=K)
            train = [d for d in all_dates if d.year != peak_date.year]
            wek_beta = fit_wekiva_ahead(K, peak_date.year) if mode == 'staged' else None
            beta_h = fit_ahead(harney, train, K, mode, wek_beta)
            beta_m = fit_ahead(monroe, train, K, mode, wek_beta)
            if beta_h is None or beta_m is None:
                continue
            h = predict_ahead(beta_h, harney, issue_date, K, mode, wek_beta)
            m = predict_ahead(beta_m, monroe, issue_date, K, mode, wek_beta)
            if h is None or m is None:
                continue
            pred = jesup_translate(h, m)
            misses.append((lbl, jesup[peak_date] - pred))
        wek_beta = fit_wekiva_ahead(K, 2022) if mode == 'staged' else None
        beta_h = fit_ahead(harney, train_dates_2022, K, mode, wek_beta)
        beta_m = fit_ahead(monroe, train_dates_2022, K, mode, wek_beta)
        errs = []
        for d in test2022:
            actual = jesup.get(d + datetime.timedelta(days=K))
            if actual is None: continue
            h = predict_ahead(beta_h, harney, d, K, mode, wek_beta)
            m = predict_ahead(beta_m, monroe, d, K, mode, wek_beta)
            if h is None or m is None: continue
            errs.append(actual - jesup_translate(h, m))
        rmse = (sum(e*e for e in errs)/len(errs))**0.5 if errs else float('nan')
        miss_str = '  '.join(f'{lbl}={mi:+.2f}' for lbl, mi in misses)
        mean_abs = sum(abs(mi) for _, mi in misses)/len(misses) if misses else float('nan')
        print(f'  mode={mode:<7} 2022RMSE={rmse:.3f}  mean|miss|={mean_abs:.3f}   [{miss_str}]')
    print()
