"""The head-diff model (jesup_headdiff_model.py) is dramatically better at k=1-3 (RMSE -28% at
k=1) but degrades past k=5 and fails badly at k=9 (Ian -1.50 ft) - the SAME failure signature as
every one-shot-to-day-9 approach tried this session. Diagnosis: a one-shot regression from TODAY's
real state straight to day+9 has no way to represent how the head-difference regime itself
evolves over 9 days - it implicitly assumes today's regime holds the whole time, which is exactly
wrong for a fast-developing storm like Ian.

This is the real fix: don't ask one regression to jump 9 days. CHAIN the validated 1-day
Harney/Monroe/Jesup step forward recursively, day by day, using each day's own PREDICTED state as
input to the next day's step - the standard architecture for this kind of problem (what a real
conceptual hydrologic model does every forecast cycle). Rain is read from the real historical
record at each step (same "perfect-rain-knowledge" convention as every other backtest in this
project, including the one-shot version above - this isolates whether the STEPPING architecture
itself helps, independent of rain-forecast-skill limitations).
"""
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
monroe = load_dv_simple('monroe_dv.rdb')
all_dates = sorted(jesup)

def load_daily_precip(path):
    out = {}
    with open(path, encoding='utf-8') as f:
        header = next(f).rstrip('\n').split(',')
        pi = header.index('precip_in')
        for line in f:
            parts = line.rstrip('\n').split(',')
            if len(parts) <= pi or parts[pi] in ('None', ''): continue
            try: out[datetime.date.fromisoformat(parts[1])] = float(parts[pi])
            except ValueError: pass
    return out

mlb, vrb, xmr, sfb = (load_daily_precip(f) for f in
                      ('mlb_daily_correct.csv', 'vrb_daily.csv', 'xmr_daily.csv', 'sfb_daily.csv'))
UPPER_BASIN = {'MLB': 0.3, 'VRB': 0.5, 'XMR': 0.2}
_per = {'MLB': mlb, 'VRB': vrb, 'XMR': xmr}
basin_rain = {}
for d in set(mlb) | set(vrb) | set(xmr):
    wsum, vsum = 0.0, 0.0
    for name, series in _per.items():
        if d in series: w = UPPER_BASIN[name]; wsum += w; vsum += w * series[d]
    if wsum > 0: basin_rain[d] = vsum / wsum

def trailing_sum(rain, d, days=14):
    total, any_data = 0.0, False
    for k in range(days):
        v = rain.get(d - datetime.timedelta(days=k))
        if v is not None: total += v; any_data = True
    return total if any_data else None

def future_sum(rain, d, k=1):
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

def fit_ols(X, Y):
    ncol = len(X[0]) + 1
    ATA = [[0.0] * ncol for _ in range(ncol)]
    ATb = [0.0] * ncol
    for xs, y in zip(X, Y):
        row = [1.0] + xs
        for i in range(ncol):
            ATb[i] += row[i] * y
            for j_ in range(ncol): ATA[i][j_] += row[i] * row[j_]
    return solve_linear(ATA, ATb)

def predict(beta, xs):
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

# --- 1-day-ahead step models, fit ONCE on real data (same architecture validated above) ---
def harney_step_feats(get_h, d):
    v, v1 = get_h(d), get_h(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, 1)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, 1)
    if None in (v, v1, tb, fb, tl, fl): return None
    return [v, v - v1, tb, fb, tl, fl]

def monroe_step_feats(get_h, get_m, d):
    v, v1 = get_m(d), get_m(d - datetime.timedelta(days=1))
    hv, hv1 = get_h(d), get_h(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, 1)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, 1)
    if None in (v, v1, hv, hv1, tb, fb, tl, fl): return None
    return [v, v - v1, tb, fb, tl, fl, hv, hv - hv1]

HEAD_THRESHOLD = -2.0  # picked by the earlier honest validation at k=1

def jesup_step_feats(get_h, get_m, get_j, d):
    j, j1 = get_j(d), get_j(d - datetime.timedelta(days=1))
    h, h1 = get_h(d), get_h(d - datetime.timedelta(days=1))
    m, m1 = get_m(d), get_m(d - datetime.timedelta(days=1))
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, 1)
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, 1)
    if None in (j, j1, h, h1, m, m1, tl, fl, tb, fb): return None
    head_diff = j - m
    below = min(0.0, head_diff - HEAD_THRESHOLD)
    above = max(0.0, head_diff - HEAD_THRESHOLD)
    return [j, j - j1, tl, fl, tb, fb, m - m1, h - h1, below, above]

def fit_step(feat_fn, target_series, dates):
    X, Y = [], []
    for d in dates:
        xs = feat_fn(d)
        target = target_series.get(d + datetime.timedelta(days=1))
        if xs is None or target is None: continue
        X.append(xs); Y.append(target)
    return fit_ols(X, Y)

def real_getter(series):
    return lambda d: series.get(d)

train_dates_2022 = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

def fit_all_steps(train_dates):
    beta_h = fit_step(lambda d: harney_step_feats(real_getter(harney), d), harney, train_dates)
    beta_m = fit_step(lambda d: monroe_step_feats(real_getter(harney), real_getter(monroe), d), monroe, train_dates)
    beta_j = fit_step(lambda d: jesup_step_feats(real_getter(harney), real_getter(monroe), real_getter(jesup), d), jesup, train_dates)
    return beta_h, beta_m, beta_j

def recurse(issue_date, K, beta_h, beta_m, beta_j):
    """Chain the 1-day step forward K times from issue_date, using predicted state past issue_date."""
    pred_h, pred_m, pred_j = {}, {}, {}
    def gh(d): return pred_h[d] if d in pred_h else harney.get(d)
    def gm(d): return pred_m[d] if d in pred_m else monroe.get(d)
    def gj(d): return pred_j[d] if d in pred_j else jesup.get(d)
    cur = issue_date
    for _ in range(K):
        xh = harney_step_feats(gh, cur)
        xm = monroe_step_feats(gh, gm, cur)
        xj = jesup_step_feats(gh, gm, gj, cur)
        if xh is None or xm is None or xj is None:
            return None
        nxt = cur + datetime.timedelta(days=1)
        pred_h[nxt] = predict(beta_h, xh)
        pred_m[nxt] = predict(beta_m, xm)
        pred_j[nxt] = predict(beta_j, xj)
        cur = nxt
    return pred_j[cur]

events = [
    ('1998-03-10', 'Winter/El Nino', 10), ('1999-11-02', 'Irene aftermath', 10),
    ('2002-09-06', 'Sept 2002 system', 10), ('2008-09-01', 'TS Fay', 10),
    ('2017-09-23', 'Irma', 10), ('2022-10-07', 'Ian', 10),
    ('2022-11-10', 'Nicole', 4), ('2024-10-19', 'Milton', 10),
]
peak_dates = {}
for date_str, label, win in events:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in jesup if abs((d - anchor).days) <= win]
    peak_dates[label] = max(window, key=lambda d: jesup[d])

for K in (1, 2, 3, 5, 9, 14):
    print(f'=========== K={K} (recursive, 1-day step chained {K}x) ===========')
    misses = []
    for date_str, lbl, win in events:
        peak_date = peak_dates[lbl]
        issue_date = peak_date - datetime.timedelta(days=K)
        train = [d for d in all_dates if d.year != peak_date.year]
        beta_h, beta_m, beta_j = fit_all_steps(train)
        pred = recurse(issue_date, K, beta_h, beta_m, beta_j)
        if pred is None:
            continue
        misses.append((lbl, jesup[peak_date] - pred))
    beta_h, beta_m, beta_j = fit_all_steps(train_dates_2022)
    errs = []
    for d in test2022:
        actual = jesup.get(d + datetime.timedelta(days=K))
        if actual is None: continue
        pred = recurse(d, K, beta_h, beta_m, beta_j)
        if pred is None: continue
        errs.append(actual - pred)
    rmse = (sum(e*e for e in errs)/len(errs))**0.5 if errs else float('nan')
    mean_abs = sum(abs(m) for _, m in misses)/len(misses) if misses else float('nan')
    print(f'  general 2022 RMSE={rmse:.3f}  n={len(errs)}   mean|miss|={mean_abs:.3f}')
    print('      [' + '  '.join(f'{l}={m:+.2f}' for l, m in misses) + ']')
    print()
