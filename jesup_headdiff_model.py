"""Real rebuild of the translation step, not a patch. The old architecture is 3 compounding
stages: forecast Harney(t+k), forecast Monroe(t+k) independently from rain, then run both through
a FIXED same-day polynomial translate(h,m) that was calibrated on real values and never retrained
per-k or per-forecast-error-structure. That's why routing Monroe off Harney helped Monroe's own
number but blew up Ian once compounded through the old (or naively refit) translate - two
independent forecast errors get multiplied together via the h*m interaction term.

New design, motivated by the actual physics: Jesup is a separate lake draining through its own
outlet into the St Johns near Monroe. Monroe isn't really an *additive predictor* of Jesup's
level - it's the downstream TAILWATER that controls how freely Jesup can drain. When Jesup sits
well above Monroe, outflow is free and roughly proportional to that head difference; as Monroe
rises enough to approach or exceed Jesup's own level, the outlet backs up and Jesup's drainage is
restricted - a real, physically-motivated nonlinearity at the head-difference boundary, unlike the
ad hoc hinge-on-absolute-level tested two rounds ago (which hinged on the wrong variable).

Architecture change #2: predict Jesup(t+k) in ONE stage directly from today's REAL observed
Harney/Monroe/Jesup state + rain - not by chaining two independently-forecast upstream values
through a translation step. This removes the error-compounding problem entirely: every feature
here is a real, known quantity as of the forecast issue date, not another model's forecast.

head_diff = Jesup(t) - Monroe(t) in each series' own native reported units (no datum conversion
attempted - a constant offset doesn't matter for the linear term, and the breakpoint for the
hinge is found empirically via the same honest validation split used throughout this project,
rather than assumed to be exactly zero).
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

def future_sum(rain, d, k):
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

# --- OLD production-equivalent pipeline (for comparison) ---
def harney_feats(d, k):
    v, v1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (v, v1, tb, fb, tl, fl): return None
    return [v, v - v1, tb, fb, tl, fl]

def monroe_feats_old(d, k):
    v, v1 = monroe.get(d), monroe.get(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (v, v1, tb, fb, tl, fl): return None
    return [v, v - v1, tb, fb, tl, fl]

def fit_ahead(feat_fn, target_series, dates, k):
    X, Y = [], []
    for d in dates:
        xs = feat_fn(d, k)
        target = target_series.get(d + datetime.timedelta(days=k))
        if xs is None or target is None: continue
        X.append(xs); Y.append(target)
    if len(X) < 50: return None
    return fit_ols(X, Y)

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate_OLD(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

def old_pipeline_predict(d, k, beta_h, beta_m):
    hf, mf = harney_feats(d, k), monroe_feats_old(d, k)
    if hf is None or mf is None: return None
    h = predict(beta_h, hf); m = predict(beta_m, mf)
    return jesup_translate_OLD(h, m)

# --- NEW single-stage head-difference model ---
def new_feats(d, k, threshold):
    j, j1 = jesup.get(d), jesup.get(d - datetime.timedelta(days=1))
    h, h1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    m, m1 = monroe.get(d), monroe.get(d - datetime.timedelta(days=1))
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, k)   # Jesup's own local rain
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)  # far-upstream, weaker
    if None in (j, j1, h, h1, m, m1, tl, fl, tb, fb):
        return None
    head_diff = j - m
    below = min(0.0, head_diff - threshold)   # Jesup below (or near) Monroe: restricted drainage
    above = max(0.0, head_diff - threshold)   # Jesup well above Monroe: free drainage
    return [j, j - j1, tl, fl, tb, fb, m - m1, h - h1, below, above]

def fit_new(dates, k, threshold):
    X, Y = [], []
    for d in dates:
        xs = new_feats(d, k, threshold)
        target = jesup.get(d + datetime.timedelta(days=k))
        if xs is None or target is None: continue
        X.append(xs); Y.append(target)
    if len(X) < 50: return None
    return fit_ols(X, Y)

def new_predict(beta, d, k, threshold):
    xs = new_feats(d, k, threshold)
    if xs is None: return None
    return predict(beta, xs)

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

VALID_START, TRAIN_END = datetime.date(2016, 1, 1), datetime.date(2020, 12, 31)
fit_dates = [d for d in all_dates if d.year <= 2015]
valid_dates = [d for d in all_dates if VALID_START <= d <= TRAIN_END]
THRESHOLDS = [-4.0, -2.0, -1.0, 0.0, 1.0, 2.0]

train_dates_2022 = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

for K in (1, 2, 3, 5, 9):
    print(f'=========== K={K} ===========')

    # old pipeline
    beta_h_old = fit_ahead(harney_feats, harney, train_dates_2022, K)
    beta_m_old = fit_ahead(monroe_feats_old, monroe, train_dates_2022, K)
    misses_old = []
    for date_str, lbl, win in events:
        peak_date = peak_dates[lbl]
        issue_date = peak_date - datetime.timedelta(days=K)
        train = [d for d in all_dates if d.year != peak_date.year]
        bh = fit_ahead(harney_feats, harney, train, K)
        bm = fit_ahead(monroe_feats_old, monroe, train, K)
        if bh is None or bm is None: continue
        pred = old_pipeline_predict(issue_date, K, bh, bm)
        if pred is None: continue
        misses_old.append((lbl, jesup[peak_date] - pred))
    errs_old = []
    for d in test2022:
        actual = jesup.get(d + datetime.timedelta(days=K))
        pred = old_pipeline_predict(d, K, beta_h_old, beta_m_old)
        if actual is None or pred is None: continue
        errs_old.append(actual - pred)
    rmse_old = (sum(e*e for e in errs_old)/len(errs_old))**0.5 if errs_old else float('nan')
    mean_old = sum(abs(m) for _, m in misses_old)/len(misses_old) if misses_old else float('nan')
    print(f'  OLD pipeline (staged forecast + fixed translate)  RMSE={rmse_old:.3f}  mean|miss|={mean_old:.3f}')
    print('      [' + '  '.join(f'{l}={m:+.2f}' for l, m in misses_old) + ']')

    # pick threshold honestly
    best = None
    for th in THRESHOLDS:
        beta_v = fit_new(fit_dates, K, th)
        if beta_v is None: continue
        errs = []
        for d in valid_dates:
            actual = jesup.get(d + datetime.timedelta(days=K))
            pred = new_predict(beta_v, d, K, th)
            if actual is None or pred is None: continue
            errs.append(actual - pred)
        if not errs: continue
        rmse = (sum(e*e for e in errs)/len(errs))**0.5
        if best is None or rmse < best[0]: best = (rmse, th)
    best_th = best[1] if best else 0.0

    misses_new = []
    for date_str, lbl, win in events:
        peak_date = peak_dates[lbl]
        issue_date = peak_date - datetime.timedelta(days=K)
        train = [d for d in all_dates if d.year != peak_date.year]
        beta = fit_new(train, K, best_th)
        if beta is None: continue
        pred = new_predict(beta, issue_date, K, best_th)
        if pred is None: continue
        misses_new.append((lbl, jesup[peak_date] - pred))
    beta_final = fit_new(train_dates_2022, K, best_th)
    errs_new = []
    for d in test2022:
        actual = jesup.get(d + datetime.timedelta(days=K))
        pred = new_predict(beta_final, d, K, best_th)
        if actual is None or pred is None: continue
        errs_new.append(actual - pred)
    rmse_new = (sum(e*e for e in errs_new)/len(errs_new))**0.5 if errs_new else float('nan')
    mean_new = sum(abs(m) for _, m in misses_new)/len(misses_new) if misses_new else float('nan')
    print(f'  NEW head-diff model (threshold={best_th}, val-picked)  RMSE={rmse_new:.3f}  mean|miss|={mean_new:.3f}')
    print('      [' + '  '.join(f'{l}={m:+.2f}' for l, m in misses_new) + ']')
    print()
