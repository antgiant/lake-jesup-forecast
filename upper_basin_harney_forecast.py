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
all_dates = sorted(jesup)

rain_by_day = {}
with open('mlb_daily_correct.csv', encoding='utf-8') as f:
    header = next(f).rstrip('\n').split(',')
    pi = header.index('precip_in')
    for line in f:
        parts = line.rstrip('\n').split(',')
        if len(parts) <= pi or parts[pi] in ('None', ''):
            continue
        try:
            rain_by_day[datetime.date.fromisoformat(parts[1])] = float(parts[pi])
        except ValueError:
            pass

def trailing_sum(d, days, lag=0):
    total, any_data = 0.0, False
    for k in range(lag, lag + days):
        v = rain_by_day.get(d - datetime.timedelta(days=k))
        if v is not None:
            total += v; any_data = True
    return total if any_data else None

def solve_linear(A, b):
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        if abs(pv) < 1e-12: continue
        for j in range(col, n+1): M[col][j] /= pv
        for r2 in range(n):
            if r2 != col:
                factor = M[r2][col]
                for j in range(col, n+1): M[r2][j] -= factor*M[col][j]
    return [M[i][n] for i in range(n)]

def base_feat(d):
    h, h1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    if h is None or h1 is None:
        return None
    return [h, h - h1]

def fit_harney_k(dates, k, rain_window=None):
    X, Y = [], []
    for d in dates:
        xs = base_feat(d)
        target = harney.get(d + datetime.timedelta(days=k))
        if xs is None or target is None:
            continue
        if rain_window is not None:
            rw = trailing_sum(d, rain_window, 0)
            if rw is None:
                continue
            xs = xs + [rw]
        X.append(xs); Y.append(target)
    ncol = len(X[0]) + 1
    ATA = [[0.0]*ncol for _ in range(ncol)]
    ATb = [0.0]*ncol
    for xs, y in zip(X, Y):
        row = [1.0] + xs
        for i in range(ncol):
            ATb[i] += row[i]*y
            for j_ in range(ncol):
                ATA[i][j_] += row[i]*row[j_]
    return solve_linear(ATA, ATb)

def predict_harney_k(beta, d, rain_window=None):
    xs = base_feat(d)
    if xs is None: return None
    if rain_window is not None:
        rw = trailing_sum(d, rain_window, 0)
        if rw is None: return None
        xs = xs + [rw]
    return beta[0] + sum(b*x for b, x in zip(beta[1:], xs))

train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

print(f'{"Horizon":>8}{"no-rain RMSE":>14}{"+rain(7d) RMSE":>16}{"+rain(14d) RMSE":>17}')
for k in [1, 2, 3, 5, 7, 10, 14]:
    beta0 = fit_harney_k(train_dates, k, None)
    beta7 = fit_harney_k(train_dates, k, 7)
    beta14 = fit_harney_k(train_dates, k, 14)
    errs0, errs7, errs14 = [], [], []
    for d in test2022:
        actual = harney.get(d + datetime.timedelta(days=k))
        if actual is None: continue
        p0 = predict_harney_k(beta0, d, None)
        p7 = predict_harney_k(beta7, d, 7)
        p14 = predict_harney_k(beta14, d, 14)
        if p0 is not None: errs0.append(actual - p0)
        if p7 is not None: errs7.append(actual - p7)
        if p14 is not None: errs14.append(actual - p14)
    rmse0 = (sum(e*e for e in errs0)/len(errs0))**0.5
    rmse7 = (sum(e*e for e in errs7)/len(errs7))**0.5
    rmse14 = (sum(e*e for e in errs14)/len(errs14))**0.5
    print(f'{k:>8}{rmse0:>14.3f}{rmse7:>16.3f}{rmse14:>17.3f}')

print()
print('=== Ian: forecasting HARNEY k days ahead, issued before the crest (Harney peaked ~2022-10-08/09) ===')
harney_peak_date = max((d for d in all_dates if datetime.date(2022,9,20) <= d <= datetime.date(2022,10,20) and d in harney), key=lambda d: harney[d])
print('Actual Harney peak:', harney[harney_peak_date], 'on', harney_peak_date)
print()
print(f'{"Issued":<12}{"Lead":>5}{"Actual":>8}{"no-rain pred":>14}{"+rain(14d) pred":>17}{"MLB trail-14d":>15}')
for k in [1, 2, 3, 5, 7, 10, 14]:
    issue_date = harney_peak_date - datetime.timedelta(days=k)
    beta0 = fit_harney_k(train_dates, k, None)
    beta14 = fit_harney_k(train_dates, k, 14)
    p0 = predict_harney_k(beta0, issue_date, None)
    p14 = predict_harney_k(beta14, issue_date, 14)
    rw = trailing_sum(issue_date, 14, 0)
    if p0 is None or p14 is None:
        print(f'{issue_date.isoformat():<12}{k:>5}  missing data')
        continue
    print(f'{issue_date.isoformat():<12}{k:>5}{harney[harney_peak_date]:>8.2f}{p0:>14.2f}{p14:>17.2f}{rw:>15.1f}')
