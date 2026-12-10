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

def trailing_sum(d, days, lag=0):
    total, any_data = 0.0, False
    for k in range(lag, lag + days):
        v = rain.get(d - datetime.timedelta(days=k))
        if v is not None:
            total += v; any_data = True
    return total if any_data else None

def future_sum(d, k):
    """Sum of ACTUAL rain from day d+1 through d+k (a perfect-forecast stand-in)."""
    total, any_data = 0.0, False
    for i in range(1, k + 1):
        v = rain.get(d + datetime.timedelta(days=i))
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
        for j in range(col, n + 1): M[col][j] /= pv
        for r2 in range(n):
            if r2 != col:
                factor = M[r2][col]
                for j in range(col, n + 1): M[r2][j] -= factor * M[col][j]
    return [M[i][n] for i in range(n)]

def fit(dates, k, series, use_future):
    X, Y = [], []
    for d in dates:
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        target = series.get(d + datetime.timedelta(days=k))
        tr = trailing_sum(d, 14)
        if None in (v, v1, target, tr):
            continue
        xs = [v, v - v1, tr]
        if use_future:
            fr = future_sum(d, k)
            if fr is None:
                continue
            xs.append(fr)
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

def predict(beta, d, series, k, use_future):
    v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
    tr = trailing_sum(d, 14)
    if None in (v, v1, tr):
        return None
    xs = [v, v - v1, tr]
    if use_future:
        fr = future_sum(d, k)
        if fr is None:
            return None
        xs.append(fr)
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

for name, series in [('Harney', harney), ('Monroe', monroe)]:
    print(f'=== {name}: trailing-rain-only vs. perfect-future-rain (ceiling test) ===')
    print(f'{"Horizon":>8}{"trailing-only RMSE":>20}{"+future-rain RMSE":>20}{"improvement":>13}')
    for k in [1, 2, 3, 5, 7, 10, 14]:
        beta_t = fit(train_dates, k, series, False)
        beta_f = fit(train_dates, k, series, True)
        et, ef = [], []
        for d in test2022:
            actual = series.get(d + datetime.timedelta(days=k))
            if actual is None:
                continue
            pt = predict(beta_t, d, series, k, False)
            pf = predict(beta_f, d, series, k, True)
            if pt is not None: et.append(actual - pt)
            if pf is not None: ef.append(actual - pf)
        rt = (sum(e * e for e in et) / len(et)) ** 0.5
        rf = (sum(e * e for e in ef) / len(ef)) ** 0.5
        print(f'{k:>8}{rt:>20.3f}{rf:>20.3f}{(1 - rf/rt)*100:>12.1f}%')
    print()
