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

rain = {}
with open('mlb_daily_correct.csv', encoding='utf-8') as f:
    header = next(f).rstrip('\n').split(',')
    pi = header.index('precip_in')
    for line in f:
        parts = line.rstrip('\n').split(',')
        if len(parts) <= pi or parts[pi] in ('None', ''):
            continue
        try:
            rain[datetime.date.fromisoformat(parts[1])] = float(parts[pi])
        except ValueError:
            pass

def trailing_sum(d, days=14, lag=0):
    total, any_data = 0.0, False
    for k in range(lag, lag + days):
        v = rain.get(d - datetime.timedelta(days=k))
        if v is not None: total += v; any_data = True
    return total if any_data else None

def future_sum(d, k):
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

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

def fit_ahead(series, dates, k, use_future):
    X, Y = [], []
    for d in dates:
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        target = series.get(d + datetime.timedelta(days=k))
        tr = trailing_sum(d)
        if None in (v, v1, target, tr):
            continue
        xs = [v, v - v1, tr]
        if use_future:
            fr = future_sum(d, k)
            if fr is None: continue
            xs.append(fr)
        X.append(xs); Y.append(target)
    ncol = len(X[0]) + 1
    ATA = [[0.0]*ncol for _ in range(ncol)]; ATb = [0.0]*ncol
    for xs, y in zip(X, Y):
        row = [1.0] + xs
        for i in range(ncol):
            ATb[i] += row[i]*y
            for j_ in range(ncol): ATA[i][j_] += row[i]*row[j_]
    return solve_linear(ATA, ATb)

def predict_ahead(beta, series, d, k, use_future):
    v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
    tr = trailing_sum(d)
    if None in (v, v1, tr): return None
    xs = [v, v - v1, tr]
    if use_future:
        fr = future_sum(d, k)
        if fr is None: return None
        xs.append(fr)
    return beta[0] + sum(b*x for b, x in zip(beta[1:], xs))

train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

print('=== End-to-end Jesup(t+k) RMSE via the full pipeline (2022 backtest) ===')
print(f'{"Horizon":>8}{"no-future-rain RMSE":>20}{"+perfect-future-rain RMSE":>26}')
horizon_rmse = {}
for k in range(1, 15):
    beta_h0 = fit_ahead(harney, train_dates, k, False)
    beta_m0 = fit_ahead(monroe, train_dates, k, False)
    beta_hf = fit_ahead(harney, train_dates, k, True)
    beta_mf = fit_ahead(monroe, train_dates, k, True)
    e0, ef = [], []
    for d in test2022:
        actual = jesup.get(d + datetime.timedelta(days=k))
        if actual is None: continue
        h0 = predict_ahead(beta_h0, harney, d, k, False); m0 = predict_ahead(beta_m0, monroe, d, k, False)
        hf = predict_ahead(beta_hf, harney, d, k, True); mf = predict_ahead(beta_mf, monroe, d, k, True)
        if h0 is not None and m0 is not None: e0.append(actual - jesup_translate(h0, m0))
        if hf is not None and mf is not None: ef.append(actual - jesup_translate(hf, mf))
    r0 = (sum(e*e for e in e0)/len(e0))**0.5
    rf = (sum(e*e for e in ef)/len(ef))**0.5
    horizon_rmse[k] = {'no_future': r0, 'perfect_future': rf}
    print(f'{k:>8}{r0:>20.3f}{rf:>26.3f}')

with open('horizon_rmse.json', 'w') as f:
    json.dump(horizon_rmse, f)

print()
print("=== Same pipeline, applied specifically to the 8 historical storm crests (perfect-future-rain case, k=9) ===")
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
misses = []
for date_str, label, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in jesup if abs((d - anchor).days) <= win]
    peak_date = max(window, key=lambda d: jesup[d])
    issue_date = peak_date - datetime.timedelta(days=K)
    train = [d for d in all_dates if d.year != peak_date.year]
    beta_h = fit_ahead(harney, train, K, True)
    beta_m = fit_ahead(monroe, train, K, True)
    h = predict_ahead(beta_h, harney, issue_date, K, True)
    m = predict_ahead(beta_m, monroe, issue_date, K, True)
    if h is None or m is None:
        print(f'{label:<18} missing data for issue date {issue_date}')
        continue
    pred = jesup_translate(h, m)
    miss = jesup[peak_date] - pred
    misses.append(miss)
    print(f'{label:<18} crest {peak_date} actual={jesup[peak_date]:.2f}  9-day-ahead pred={pred:.2f}  miss={miss:+.2f}')

mean_abs = sum(abs(m) for m in misses)/len(misses)
print()
print(f'Mean |miss| at 9-day lead across these 8 events: {mean_abs:.3f} ft')
