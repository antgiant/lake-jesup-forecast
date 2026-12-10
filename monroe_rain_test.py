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
            total += v
            any_data = True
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

def base_feat(d):
    h = harney.get(d)
    m, m1 = monroe.get(d), monroe.get(d - datetime.timedelta(days=1))
    if h is None or m is None or m1 is None:
        return None
    return [h, m, m - m1]

def fit_monroe_k(dates, k, rw=None):
    X, Y = [], []
    for d in dates:
        xs = base_feat(d)
        target = monroe.get(d + datetime.timedelta(days=k))
        if xs is None or target is None:
            continue
        if rw is not None:
            r = trailing_sum(d, rw, 0)
            if r is None:
                continue
            xs = xs + [r]
        X.append(xs); Y.append(target)
    ncol = len(X[0]) + 1
    ATA = [[0.0] * ncol for _ in range(ncol)]
    ATb = [0.0] * ncol
    for xs, y in zip(X, Y):
        row = [1.0] + xs
        for i in range(ncol):
            ATb[i] += row[i] * y
            for j_ in range(ncol):
                ATA[i][j_] += row[i] * row[j_]
    return solve_linear(ATA, ATb)

def predict_monroe_k(beta, d, rw=None):
    xs = base_feat(d)
    if xs is None:
        return None
    if rw is not None:
        r = trailing_sum(d, rw, 0)
        if r is None:
            return None
        xs = xs + [r]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

print('{:>8}{:>14}{:>17}'.format('Horizon', 'no-rain RMSE', '+rain(14d) RMSE'))
for k in [1, 2, 3, 5, 7, 10, 14]:
    beta0 = fit_monroe_k(train_dates, k, None)
    beta14 = fit_monroe_k(train_dates, k, 14)
    e0, e14 = [], []
    for d in test2022:
        actual = monroe.get(d + datetime.timedelta(days=k))
        if actual is None:
            continue
        p0 = predict_monroe_k(beta0, d, None)
        p14 = predict_monroe_k(beta14, d, 14)
        if p0 is not None: e0.append(actual - p0)
        if p14 is not None: e14.append(actual - p14)
    r0 = (sum(e * e for e in e0) / len(e0)) ** 0.5
    r14 = (sum(e * e for e in e14) / len(e14)) ** 0.5
    print('{:>8}{:>14.3f}{:>17.3f}'.format(k, r0, r14))
