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

rain_by_day = defaultdict(float)
with open('mlb_precip_raw.csv', encoding='utf-8') as f:
    next(f)
    for line in f:
        parts = line.rstrip('\n').split(',')
        if len(parts) < 3: continue
        date = parts[1][:10]
        val = parts[2]
        if val in ('M', ''): continue
        if val == 'T':
            val = 0.0
        try:
            rain_by_day[datetime.date.fromisoformat(date)] += float(val)
        except ValueError:
            pass
print('Melbourne rainfall days parsed:', len(rain_by_day), 'range', min(rain_by_day), 'to', max(rain_by_day))

def trailing_sum(d, days, lag=0):
    total = 0.0
    any_data = False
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
        for j in range(col, n+1): M[col][j] /= pv
        for r2 in range(n):
            if r2 != col:
                factor = M[r2][col]
                for j in range(col, n+1): M[r2][j] -= factor*M[col][j]
    return [M[i][n] for i in range(n)]

def feat(d, extra_keys):
    h, m = harney.get(d), monroe.get(d)
    if h is None or m is None:
        return None
    xs = [h, m, h*m]
    for key in extra_keys:
        kind, a, b = key
        if kind == 'sum':
            v = trailing_sum(d, a, b)
        xs.append(v)
    if any(x is None for x in xs):
        return None
    return xs

def fit(dates, extra_keys):
    X, Y = [], []
    for d in dates:
        xs = feat(d, extra_keys)
        if xs is None: continue
        X.append(xs); Y.append(jesup[d])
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

def predict(beta, d, extra_keys):
    xs = feat(d, extra_keys)
    if xs is None: return None
    return beta[0] + sum(b*x for b, x in zip(beta[1:], xs))

def eval_rmse(beta, dates, extra_keys):
    errs = [jesup[d] - predict(beta, d, extra_keys) for d in dates if predict(beta, d, extra_keys) is not None]
    n = len(errs)
    return (sum(e*e for e in errs)/n)**0.5, n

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
peak_dates = {}
for date_str, label, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in jesup if abs((d - anchor).days) <= win]
    peak_dates[label] = max(window, key=lambda d: jesup[d])

SPECS = {
    'baseline (H, M, H*M)':                    [],
    '+ MLB trail-7d (lag 0)':                  [('sum', 7, 0)],
    '+ MLB trail-14d (lag 0)':                 [('sum', 14, 0)],
    '+ MLB trail-7d lag3 (days -10..-3)':      [('sum', 7, 3)],
    '+ MLB trail-10d lag2 (days -11..-2)':     [('sum', 10, 2)],
    '+ MLB trail-7d(lag0) + trail-7d(lag7)':   [('sum', 7, 0), ('sum', 7, 7)],
    '+ MLB trail-14d(lag0) + trail-14d(lag14)':[('sum', 14, 0), ('sum', 14, 14)],
}

ian_start, ian_end = datetime.date(2022, 9, 20), datetime.date(2022, 12, 31)
train_dates = [d for d in all_dates if d.year != 2022]
ian_dates = [d for d in all_dates if ian_start <= d <= ian_end]

print()
print(f'{"Model":<45}{"Train RMSE":>12}{"Ian RMSE":>11}{"n":>8}')
for name, extra in SPECS.items():
    beta = fit(train_dates, extra)
    train_rmse, n_train = eval_rmse(beta, train_dates, extra)
    ian_rmse, n_ian = eval_rmse(beta, ian_dates, extra)
    print(f'{name:<45}{train_rmse:>12.4f}{ian_rmse:>11.4f}{n_train:>8}')

print()
print("=== Out-of-sample storm track record (refit excluding each event's year) ===")
for name, extra in SPECS.items():
    misses = []
    for date_str, label, win in events:
        peak_date = peak_dates[label]
        train = [d for d in all_dates if d.year != peak_date.year]
        beta = fit(train, extra)
        p = predict(beta, peak_date, extra)
        if p is None:
            continue
        misses.append(jesup[peak_date] - p)
    mean_abs = sum(abs(m) for m in misses)/len(misses)
    mean_signed = sum(misses)/len(misses)
    print(f'{name:<45} mean|miss|={mean_abs:.3f}  signed={mean_signed:+.3f}  per-event: ' +
          ', '.join(f'{m:+.2f}' for m in misses))
