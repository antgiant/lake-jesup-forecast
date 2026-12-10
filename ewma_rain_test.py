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

def load_daily_precip(path):
    out = {}
    with open(path, encoding='utf-8') as f:
        header = next(f).rstrip('\n').split(',')
        pi = header.index('precip_in')
        for line in f:
            parts = line.rstrip('\n').split(',')
            if len(parts) <= pi or parts[pi] in ('None', ''):
                continue
            try:
                out[datetime.date.fromisoformat(parts[1])] = float(parts[pi])
            except ValueError:
                pass
    return out

mlb = load_daily_precip('mlb_daily_correct.csv')
vrb = load_daily_precip('vrb_daily.csv')
xmr = load_daily_precip('xmr_daily.csv')
sfb = load_daily_precip('sfb_daily.csv')
basin_mean = {}
for d in set(mlb) | set(vrb) | set(xmr):
    vals = [s[d] for s in (mlb, vrb, xmr) if d in s]
    if vals:
        basin_mean[d] = sum(vals) / len(vals)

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

def build_ewma(rain, half_life):
    """S(t) = decay*S(t-1) + rain(t), computed once over the full sorted date range -
    an antecedent-precipitation-index style leaky integrator (continuous 'storage' state),
    not a flat trailing window."""
    decay = 0.5 ** (1.0 / half_life)
    dates = sorted(rain)
    if not dates:
        return {}
    d0, d1 = dates[0], dates[-1]
    out = {}
    s = 0.0
    d = d0
    while d <= d1:
        s = s * decay + rain.get(d, 0.0)
        out[d] = s
        d += datetime.timedelta(days=1)
    return out

def future_sum(rain, d, k):
    total, any_data = 0.0, False
    for i in range(1, k + 1):
        v = rain.get(d + datetime.timedelta(days=i))
        if v is not None: total += v; any_data = True
    return total if any_data else None

def future_ewma_delta(ewma, rain, d, k, half_life):
    """Project the leaky-bucket state forward k days using future rain, return the
    resulting state (not just a flat sum) - the 'integral with memory' for the future side."""
    decay = 0.5 ** (1.0 / half_life)
    s = ewma.get(d)
    if s is None:
        return None
    for i in range(1, k + 1):
        v = rain.get(d + datetime.timedelta(days=i))
        if v is None:
            return None
        s = s * decay + v
    return s

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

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
peak_dates = {}
for date_str, label, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in jesup if abs((d - anchor).days) <= win]
    peak_dates[label] = max(window, key=lambda d: jesup[d])

train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

for half_life in [3, 5, 7, 10, 14]:
    basin_ewma = build_ewma(basin_mean, half_life)
    local_ewma = build_ewma(sfb, half_life)

    def feat(d, k):
        v = harney.get(d)  # placeholder, real series passed separately
        rb = basin_ewma.get(d)
        rl = local_ewma.get(d)
        frb = future_ewma_delta(basin_ewma, basin_mean, d, k, half_life)
        frl = future_ewma_delta(local_ewma, sfb, d, k, half_life)
        return rb, rl, frb, frl

    def fit_ahead(series, dates, k):
        X, Y = [], []
        for d in dates:
            v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
            target = series.get(d + datetime.timedelta(days=k))
            rb, rl, frb, frl = feat(d, k)
            if None in (v, v1, target, rb, rl, frb, frl):
                continue
            X.append([v, v - v1, rb, frb, rl, frl]); Y.append(target)
        return fit_ols(X, Y), len(X)

    def predict_ahead(beta, series, d, k):
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        rb, rl, frb, frl = feat(d, k)
        if None in (v, v1, rb, rl, frb, frl):
            return None
        xs = [v, v - v1, rb, frb, rl, frl]
        return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

    print(f'=== EWMA half-life = {half_life} days ===')
    misses = []
    for date_str, label, win in events:
        peak_date = peak_dates[label]
        issue_date = peak_date - datetime.timedelta(days=K)
        train = [d for d in all_dates if d.year != peak_date.year]
        beta_h, _ = fit_ahead(harney, train, K)
        beta_m, _ = fit_ahead(monroe, train, K)
        h = predict_ahead(beta_h, harney, issue_date, K)
        m = predict_ahead(beta_m, monroe, issue_date, K)
        if h is None or m is None:
            continue
        pred = jesup_translate(h, m)
        miss = jesup[peak_date] - pred
        misses.append((label, miss))
    for label, miss in misses:
        print(f'  {label:<18} miss={miss:+.2f}')
    print(f'  mean|miss| = {sum(abs(m) for _,m in misses)/len(misses):.3f}  (n={len(misses)})')

    beta_h, _ = fit_ahead(harney, train_dates, K)
    beta_m, _ = fit_ahead(monroe, train_dates, K)
    errs = []
    for d in test2022:
        actual = jesup.get(d + datetime.timedelta(days=K))
        if actual is None: continue
        h = predict_ahead(beta_h, harney, d, K); m = predict_ahead(beta_m, monroe, d, K)
        if h is None or m is None: continue
        errs.append(actual - jesup_translate(h, m))
    if errs:
        print(f'  general 2022 RMSE = {(sum(e*e for e in errs)/len(errs))**0.5:.3f}  n={len(errs)}')
    print()
