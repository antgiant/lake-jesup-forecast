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
all_dates = sorted(jesup)

surge_raw = json.load(open('mayport_surge_full.json'))
mayport_surge = {datetime.date.fromisoformat(k): v for k, v in surge_raw.items()}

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

SURGE_LAG = 5
def surge_stage1_beta(k, exclude_year):
    X, Y = [], []
    for d in sorted(mayport_surge):
        if d.year == exclude_year: continue
        src = mayport_surge.get(d)
        target = harney.get(d + datetime.timedelta(days=k))
        h_now = harney.get(d)
        if src is None or target is None or h_now is None: continue
        fut = mayport_surge.get(d + datetime.timedelta(days=k - SURGE_LAG)) if k >= SURGE_LAG else None
        X.append([src, fut if fut is not None else 0.0]); Y.append(target - h_now)
    return fit_ols(X, Y)

def surge_forecast(beta, d, k):
    src = mayport_surge.get(d)
    if src is None: return None
    fut = mayport_surge.get(d + datetime.timedelta(days=k - SURGE_LAG)) if k >= SURGE_LAG else None
    feats = [src, fut if fut is not None else 0.0]
    return beta[0] + sum(b*x for b,x in zip(beta[1:], feats))

events = [
    ('2002-09-06', 'Sept 2002 system', 10), ('2008-09-01', 'TS Fay', 10),
    ('2017-09-23', 'Irma', 10), ('2022-10-07', 'Ian', 10),
    ('2022-11-10', 'Nicole', 4), ('2024-10-19', 'Milton', 10),
]
K = 9
peak_dates = {}
for date_str, label, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in jesup if abs((d - anchor).days) <= win]
    peak_dates[label] = max(window, key=lambda d: jesup[d])

# raw Mayport surge AT issue date, and the fitted surge-driven delta, for each storm
current_misses = {  # from the production backtest earlier this session
    'Sept 2002 system': 0.49, 'TS Fay': -0.14, 'Irma': 0.07, 'Ian': 0.03, 'Nicole': -0.55, 'Milton': 1.65,
}
print(f'{"event":<18}{"miss":>8}{"raw_surge_at_issue":>20}{"fitted_surge_delta":>20}')
rows = []
for date_str, label, win in events:
    peak_date = peak_dates[label]
    issue_date = peak_date - datetime.timedelta(days=K)
    beta = surge_stage1_beta(K, exclude_year=peak_date.year)
    raw = mayport_surge.get(issue_date)
    delta = surge_forecast(beta, issue_date, K)
    rows.append((label, current_misses[label], raw, delta))
    print(f'{label:<18}{current_misses[label]:>+8.2f}{raw:>20.3f}{delta:>20.3f}')

def corr(xs, ys):
    n = len(xs)
    mx, my = sum(xs)/n, sum(ys)/n
    sxy = sum((x-mx)*(y-my) for x,y in zip(xs,ys))
    sxx = sum((x-mx)**2 for x in xs); syy = sum((y-my)**2 for y in ys)
    return sxy/(sxx*syy)**0.5 if sxx>0 and syy>0 else 0.0

misses = [r[1] for r in rows]
raws = [r[2] for r in rows]
deltas = [r[3] for r in rows]
absmisses = [abs(r[1]) for r in rows]
print(f'\ncorr(miss, raw surge at issue)       = {corr(misses, raws):+.2f}')
print(f'corr(|miss|, raw surge at issue)     = {corr(absmisses, [abs(r) for r in raws]):+.2f}')
print(f'corr(miss, fitted surge delta)       = {corr(misses, deltas):+.2f}')
print(f'corr(|miss|, |fitted surge delta|)   = {corr(absmisses, [abs(d) for d in deltas]):+.2f}')
print('(n=6, very low statistical power - read as directional/physical plausibility check, not a fit)')
