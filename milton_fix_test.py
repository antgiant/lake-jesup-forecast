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
rain = {}
for d in set(mlb) | set(vrb) | set(xmr):
    vals = [s[d] for s in (mlb, vrb, xmr) if d in s]
    if vals:
        rain[d] = max(vals)

def trailing_sum(d, days=14):
    total, any_data = 0.0, False
    for k in range(days):
        v = rain.get(d - datetime.timedelta(days=k))
        if v is not None: total += v; any_data = True
    return total if any_data else None

def future_sum(d, k):
    total, any_data = 0.0, False
    for i in range(1, k + 1):
        v = rain.get(d + datetime.timedelta(days=i))
        if v is not None: total += v; any_data = True
    return total if any_data else None

def future_max_day(d, k):
    """Peak single-day rain in the future window - an intensity signal, not just total."""
    vals = [rain.get(d + datetime.timedelta(days=i)) for i in range(1, k + 1)]
    vals = [v for v in vals if v is not None]
    return max(vals) if vals else None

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

def featset(d, k, variant):
    v, v1 = None, None
    tr = trailing_sum(d)
    fr = future_sum(d, k)
    fm = future_max_day(d, k)
    if tr is None or fr is None:
        return None
    if variant == 'linear':
        return ['tr_fr', tr, fr]
    if variant == 'quad':
        return ['tr_fr_fr2', tr, fr, fr * fr]
    if variant == 'intensity':
        if fm is None: return None
        return ['tr_fr_fm', tr, fr, fm]
    if variant == 'quad_intensity':
        if fm is None: return None
        return ['tr_fr_fr2_fm', tr, fr, fr * fr, fm]

def build_xy(series, dates, k, variant):
    X, Y = [], []
    for d in dates:
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        target = series.get(d + datetime.timedelta(days=k))
        f = featset(d, k, variant)
        if v is None or v1 is None or target is None or f is None:
            continue
        xs = [v, v - v1] + f[1:]
        X.append(xs); Y.append(target)
    return X, Y

def fit(X, Y):
    ncol = len(X[0]) + 1
    ATA = [[0.0] * ncol for _ in range(ncol)]
    ATb = [0.0] * ncol
    for xs, y in zip(X, Y):
        row = [1.0] + xs
        for i in range(ncol):
            ATb[i] += row[i] * y
            for j in range(ncol):
                ATA[i][j] += row[i] * row[j]
    return solve_linear(ATA, ATb)

def predict_with(beta, series, d, k, variant):
    v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
    f = featset(d, k, variant)
    if v is None or v1 is None or f is None:
        return None
    xs = [v, v - v1] + f[1:]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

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

for variant in ['linear', 'quad', 'intensity', 'quad_intensity']:
    print(f'=== variant: {variant} ===')
    misses = []
    for date_str, label, win in events:
        peak_date = peak_dates[label]
        issue_date = peak_date - datetime.timedelta(days=K)
        train = [d for d in all_dates if d.year != peak_date.year]
        Xh, Yh = build_xy(harney, train, K, variant)
        Xm, Ym = build_xy(monroe, train, K, variant)
        if not Xh or not Xm:
            continue
        beta_h = fit(Xh, Yh); beta_m = fit(Xm, Ym)
        h = predict_with(beta_h, harney, issue_date, K, variant)
        m = predict_with(beta_m, monroe, issue_date, K, variant)
        if h is None or m is None:
            print(f'  {label:<18} missing data')
            continue
        pred = jesup_translate(h, m)
        miss = jesup[peak_date] - pred
        misses.append((label, miss))
        print(f'  {label:<18} actual={jesup[peak_date]:.2f}  pred={pred:.2f}  miss={miss:+.2f}')
    mean_abs = sum(abs(m) for _, m in misses) / len(misses)
    print(f'  mean|miss| = {mean_abs:.3f}')
    print()
