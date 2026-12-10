import csv, datetime, json

def load_dv_simple(path, col_idx=3):
    out = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or not line.strip():
                continue
            parts = line.rstrip('\n').split('\t')
            if parts[0] == 'agency_cd' or parts[1] == '15s':
                continue
            date, val = parts[2], parts[col_idx]
            if val == '':
                continue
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

# What were Harney/Monroe actually doing at each storm's crest? (helps pick sane thresholds)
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
print('Harney/Monroe at each storm crest (for picking thresholds):')
peak_dates = {}
for date_str, label, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in jesup if abs((d - anchor).days) <= win]
    peak_date = max(window, key=lambda d: jesup[d])
    peak_dates[label] = peak_date
    print(f'  {label:<18} {peak_date}  harney={harney.get(peak_date)}  monroe={monroe.get(peak_date)}  jesup={jesup[peak_date]:.2f}')
print()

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

def features(d, th_h, th_m, use_interaction, use_quad):
    h, m = harney.get(d), monroe.get(d)
    if h is None or m is None:
        return None
    xs = [h, m]
    if th_h is not None:
        xs.append(max(0.0, h - th_h))
    if th_m is not None:
        xs.append(max(0.0, m - th_m))
    if use_interaction:
        xs.append(h * m)
    if use_quad:
        xs.append(h * h)
        xs.append(m * m)
    return xs

def fit(dates, th_h=None, th_m=None, interaction=False, quad=False):
    X, Y = [], []
    for d in dates:
        xs = features(d, th_h, th_m, interaction, quad)
        if xs is None:
            continue
        X.append(xs); Y.append(jesup[d])
    ncol = len(X[0]) + 1
    ATA = [[0.0]*ncol for _ in range(ncol)]
    ATb = [0.0]*ncol
    for xs, y in zip(X, Y):
        row = [1.0] + xs
        for i in range(ncol):
            ATb[i] += row[i]*y
            for j in range(ncol):
                ATA[i][j] += row[i]*row[j]
    return solve_linear(ATA, ATb)

def predict(beta, d, th_h, th_m, interaction, quad):
    xs = features(d, th_h, th_m, interaction, quad)
    if xs is None:
        return None
    return beta[0] + sum(b*x for b, x in zip(beta[1:], xs))

def eval_rmse(beta, dates, th_h, th_m, interaction, quad):
    errs = []
    for d in dates:
        p = predict(beta, d, th_h, th_m, interaction, quad)
        if p is not None:
            errs.append(jesup[d] - p)
    n = len(errs)
    rmse = (sum(e*e for e in errs)/n)**0.5
    return rmse, n

SPECS = {
    'baseline (harney, monroe)':                     dict(th_h=None, th_m=None, interaction=False, quad=False),
    '+ hinge @ major (H>10, M>8)':                    dict(th_h=10.0, th_m=8.0, interaction=False, quad=False),
    '+ hinge @ moderate (H>9, M>7)':                  dict(th_h=9.0, th_m=7.0, interaction=False, quad=False),
    '+ hinge @ action (H>6, M>4.2)':                  dict(th_h=6.0, th_m=4.2, interaction=False, quad=False),
    '+ interaction (H*M)':                            dict(th_h=None, th_m=None, interaction=True, quad=False),
    '+ quadratic (H^2, M^2)':                         dict(th_h=None, th_m=None, interaction=False, quad=True),
    '+ hinge@major + interaction':                    dict(th_h=10.0, th_m=8.0, interaction=True, quad=False),
}

ian_start, ian_end = datetime.date(2022, 9, 20), datetime.date(2022, 12, 31)
train_dates_excl2022 = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]
ian_dates = [d for d in test2022 if ian_start <= d <= ian_end]

print(f'{"Model":<36}{"Train RMSE":>12}{"Ian RMSE":>12}')
for name, spec in SPECS.items():
    beta = fit(train_dates_excl2022, **spec)
    train_rmse, _ = eval_rmse(beta, train_dates_excl2022, **spec)
    ian_rmse, _ = eval_rmse(beta, ian_dates, **spec)
    print(f'{name:<36}{train_rmse:>12.4f}{ian_rmse:>12.4f}')

print()
print("=== Out-of-sample storm track record (refit excluding each event's year) ===")
for name, spec in SPECS.items():
    misses = []
    for date_str, label, win in events:
        peak_date = peak_dates[label]
        train = [d for d in all_dates if d.year != peak_date.year]
        beta = fit(train, **spec)
        p = predict(beta, peak_date, **spec)
        if p is None:
            continue
        misses.append(jesup[peak_date] - p)
    mean_abs = sum(abs(m) for m in misses)/len(misses)
    mean_signed = sum(misses)/len(misses)
    print(f'{name:<36} mean|miss|={mean_abs:.3f} ft   mean signed miss={mean_signed:+.3f} ft   per-event: ' +
          ', '.join(f'{m:+.2f}' for m in misses))
