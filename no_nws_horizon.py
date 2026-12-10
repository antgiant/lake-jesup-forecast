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

def feat(d):
    j, j1 = jesup.get(d), jesup.get(d - datetime.timedelta(days=1))
    h, h1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    m, m1 = monroe.get(d), monroe.get(d - datetime.timedelta(days=1))
    if None in (j, j1, h, h1, m, m1):
        return None
    return [j, h, m, h*m, j - j1, h - h1, m - m1]

def fit(dates, k):
    X, Y = [], []
    for d in dates:
        xs = feat(d)
        dk = d + datetime.timedelta(days=k)
        y = jesup.get(dk)
        if xs is None or y is None:
            continue
        X.append(xs); Y.append(y)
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

def predict(beta, d):
    xs = feat(d)
    if xs is None: return None
    return beta[0] + sum(b*x for b, x in zip(beta[1:], xs))

HORIZONS = [1, 2, 3, 5, 7, 10, 14, 21, 28]
train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

print(f'{"Horizon (days)":>15}{"2022 RMSE":>12}{"Naive-persist RMSE":>20}')
for k in HORIZONS:
    beta = fit(train_dates, k)
    errs, errs_naive = [], []
    for d in test2022:
        dk = d + datetime.timedelta(days=k)
        actual = jesup.get(dk)
        p = predict(beta, d)
        if actual is None or p is None:
            continue
        errs.append(actual - p)
        errs_naive.append(actual - jesup[d])  # naive: "it'll still be where it is today"
    rmse = (sum(e*e for e in errs)/len(errs))**0.5
    rmse_naive = (sum(e*e for e in errs_naive)/len(errs_naive))**0.5
    print(f'{k:>15}{rmse:>12.3f}{rmse_naive:>20.3f}')

print()
print('=== Ian: what would a k-day-ahead, NWS-free forecast issued BEFORE the crest have said? ===')
crest_date = datetime.date(2022, 10, 8)
actual_crest = jesup[crest_date]
print(f'Actual crest: {actual_crest:.2f} ft on {crest_date}')
print()
print(f'{"Issued on":<14}{"Lead (days)":>12}{"Harney then":>13}{"Monroe then":>13}{"Jesup then":>12}{"Predicted crest":>17}{"Miss":>8}')
for k in HORIZONS:
    issue_date = crest_date - datetime.timedelta(days=k)
    beta = fit(train_dates, k)
    p = predict(beta, issue_date)
    if p is None:
        print(f'{issue_date.isoformat():<14}{k:>12}  (missing data)')
        continue
    miss = actual_crest - p
    print(f'{issue_date.isoformat():<14}{k:>12}{harney.get(issue_date, float("nan")):>13.2f}'
          f'{monroe.get(issue_date, float("nan")):>13.2f}{jesup.get(issue_date, float("nan")):>12.2f}'
          f'{p:>17.2f}{miss:>+8.2f}')
