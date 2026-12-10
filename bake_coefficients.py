"""One-time computation of the staged-model coefficients for predict_jesup_crest.py, so the
live tool doesn't need to refetch/refit 30 years of history on every run. Prints Python dict
literals ready to paste in. Uses exclude_year=2022, matching the held-out-test-year convention
already used for the primary BETA0/BETA_HARNEY/etc constants in that file."""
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

surge_raw = json.load(open('mayport_surge_full.json'))
mayport_surge = {datetime.date.fromisoformat(k): v for k, v in surge_raw.items()}

EXCLUDE_YEAR = 2022
SURGE_LAG = 5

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

def wekiva_stage1_beta(k):
    X, Y = [], []
    for d in sorted(wek_rain):
        if d.year == EXCLUDE_YEAR: continue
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

def surge_stage1_beta(series, k):
    X, Y = [], []
    for d in sorted(mayport_surge):
        if d.year == EXCLUDE_YEAR: continue
        src = mayport_surge.get(d)
        h_now = series.get(d)
        target = series.get(d + datetime.timedelta(days=k))
        if src is None or h_now is None or target is None: continue
        fut = mayport_surge.get(d + datetime.timedelta(days=k - SURGE_LAG)) if k >= SURGE_LAG else None
        X.append([src, fut if fut is not None else 0.0]); Y.append(target - h_now)
    return fit_ols(X, Y)

def surge_forecast(beta, d, k):
    src = mayport_surge.get(d)
    if src is None: return None
    fut = mayport_surge.get(d + datetime.timedelta(days=k - SURGE_LAG)) if k >= SURGE_LAG else None
    return beta[0] + beta[1]*src + beta[2]*(fut if fut is not None else 0.0)

def fit_ahead(series, k, wek_beta, surge_beta):
    dates = sorted(series)
    X, Y = [], []
    for d in dates:
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        target = series.get(d + datetime.timedelta(days=k))
        rb, frb = trailing_sum(basin_mean, d), future_sum(basin_mean, d, k)
        rl, frl = trailing_sum(sfb, d), future_sum(sfb, d, k)
        wf = wekiva_forecast(wek_beta, d, k)
        sf = surge_forecast(surge_beta, d, k)
        if None in (v, v1, target, rb, frb, rl, frl, wf, sf): continue
        X.append([v, v - v1, rb, frb, rl, frl, wf, sf]); Y.append(target)
    return fit_ols(X, Y)

WEK_BETA, SURGE_BETA_H, SURGE_BETA_M, HARNEY_BETA, MONROE_BETA = {}, {}, {}, {}, {}
for k in range(1, 15):
    wek_beta = wekiva_stage1_beta(k)
    surge_beta_h = surge_stage1_beta(harney, k)
    surge_beta_m = surge_stage1_beta(monroe, k)
    WEK_BETA[k] = wek_beta
    SURGE_BETA_H[k] = surge_beta_h
    SURGE_BETA_M[k] = surge_beta_m
    HARNEY_BETA[k] = fit_ahead(harney, k, wek_beta, surge_beta_h)
    MONROE_BETA[k] = fit_ahead(monroe, k, wek_beta, surge_beta_m)
    print(f'k={k} done', flush=True)

def fmt(d, name):
    lines = [f'{name} = {{']
    for k in sorted(d):
        lines.append(f'    {k}: {d[k]!r},')
    lines.append('}')
    return '\n'.join(lines)

with open('baked_coefficients.py', 'w') as f:
    f.write(fmt(WEK_BETA, 'WEK_BETA') + '\n\n')
    f.write(fmt(SURGE_BETA_H, 'SURGE_BETA_H') + '\n\n')
    f.write(fmt(SURGE_BETA_M, 'SURGE_BETA_M') + '\n\n')
    f.write(fmt(HARNEY_BETA, 'HARNEY_BETA') + '\n\n')
    f.write(fmt(MONROE_BETA, 'MONROE_BETA') + '\n')
print('wrote baked_coefficients.py')
