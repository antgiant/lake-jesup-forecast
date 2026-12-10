import csv, datetime, json
from collections import defaultdict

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
    return fit_ols(X, Y)

def predict_wekiva_ahead(beta, d, k):
    v, v1 = wekiva.get(d), wekiva.get(d - datetime.timedelta(days=1))
    rw = trailing_sum(wek_rain, d)
    frw = future_sum(wek_rain, d, k)
    if None in (v, v1, rw, frw): return None
    return beta[0] + beta[1] * v + beta[2] * (v - v1) + beta[3] * rw + beta[4] * frw

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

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

K = 9
train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

wek_beta = fit_wekiva_ahead(K, exclude_year=2022)
beta_h = fit_stage2(harney, train_dates, K, wek_beta)
beta_m = fit_stage2(monroe, train_dates, K, wek_beta)

# RMSE by month, full 2022 - to isolate "normal wet season" vs "Ian" months
by_month_errs = defaultdict(list)
for d in test2022:
    actual = jesup.get(d + datetime.timedelta(days=K))
    if actual is None: continue
    h = predict_stage2(beta_h, harney, d, K, wek_beta)
    m = predict_stage2(beta_m, monroe, d, K, wek_beta)
    if h is None or m is None: continue
    by_month_errs[d.month].append(actual - jesup_translate(h, m))

print('RMSE by month, 2022 (9-day-ahead), staged model:')
month_names = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
for mo in range(1, 13):
    errs = by_month_errs.get(mo, [])
    if errs:
        rmse = (sum(e*e for e in errs)/len(errs))**0.5
        mean_abs = sum(abs(e) for e in errs)/len(errs)
        print(f'  {month_names[mo-1]}: n={len(errs):3d}  RMSE={rmse:.3f} ft  mean|err|={mean_abs:.3f} ft')

print()
print('=== Normal wet-season days only (Jun-Aug 2022, before Ian) ===')
summer_errs = [e for mo in (6,7,8) for e in by_month_errs.get(mo, [])]
if summer_errs:
    rmse = (sum(e*e for e in summer_errs)/len(summer_errs))**0.5
    mean_abs = sum(abs(e) for e in summer_errs)/len(summer_errs)
    maxerr = max(abs(e) for e in summer_errs)
    print(f'n={len(summer_errs)}  RMSE={rmse:.3f} ft  mean|err|={mean_abs:.3f} ft  worst single case={maxerr:.3f} ft')

print()
print('=== Full year except Sep20-Dec31 (the Ian/Nicole window) ===')
non_storm_errs = []
for d in test2022:
    if datetime.date(2022,9,20) <= d <= datetime.date(2022,12,31):
        continue
    actual = jesup.get(d + datetime.timedelta(days=K))
    if actual is None: continue
    h = predict_stage2(beta_h, harney, d, K, wek_beta)
    m = predict_stage2(beta_m, monroe, d, K, wek_beta)
    if h is None or m is None: continue
    non_storm_errs.append(actual - jesup_translate(h, m))
rmse = (sum(e*e for e in non_storm_errs)/len(non_storm_errs))**0.5
mean_abs = sum(abs(e) for e in non_storm_errs)/len(non_storm_errs)
print(f'n={len(non_storm_errs)}  RMSE={rmse:.3f} ft  mean|err|={mean_abs:.3f} ft')

print()
print('=== A specific ordinary summer thunderstorm case ===')
# find a random mid-summer day with a decent, but very ordinary, local rain event and no named storm context
import random
candidates = []
for d in test2022:
    if d.month not in (6,7,8): continue
    r0 = sfb.get(d)
    if r0 is not None and 0.5 <= r0 <= 2.0:
        candidates.append(d)
if candidates:
    d = candidates[len(candidates)//2]
    actual = jesup.get(d + datetime.timedelta(days=K))
    h = predict_stage2(beta_h, harney, d, K, wek_beta)
    m = predict_stage2(beta_m, monroe, d, K, wek_beta)
    pred = jesup_translate(h, m) if (h is not None and m is not None) else None
    print(f'Example: ordinary thunderstorm on {d} ({sfb.get(d):.2f} in at Sanford that day)')
    print(f'  Jesup actual {K} days later ({d + datetime.timedelta(days=K)}): {actual:.3f} ft')
    print(f'  Jesup predicted: {pred:.3f} ft' if pred is not None else '  prediction unavailable')
    if actual is not None and pred is not None:
        print(f'  miss: {actual - pred:+.3f} ft')
