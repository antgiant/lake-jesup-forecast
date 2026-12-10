"""routed_monroe_model.py found something important but incomplete: adding routed Harney to
Monroe's own k-day-ahead forecast genuinely improves Monroe's OWN accuracy at every lead time
(3-7%, growing with k) - but plugging that improved Monroe forecast into the existing FIXED
jesup_translate polynomial (JB0,JBH,JBM,JBI, one fixed set of coefficients reused for every lead
time) didn't help end-to-end, and made Ian notably worse at k=9.

Diagnosis: jesup_translate's coefficients were calibrated once on REAL same-day Harney/Monroe
values -> real Jesup (perfect information), then reused as-is for every k-day-ahead forecast by
plugging in imperfect FORECASTS instead. It was never refit against what the forecast pipeline
actually hands it, and it's the same formula regardless of lead time. That's the real gap - not
the routing idea itself, which the Monroe-only numbers already validate.

This refits the Harney/Monroe -> Jesup translation SEPARATELY FOR EACH k, trained directly on
(forecast_harney(t+k), forecast_monroe(t+k)) -> actual_jesup(t+k) pairs - so the translation step
learns to compensate for whatever error pattern the upstream forecasts actually have at that
specific horizon, instead of assuming perfect inputs. Compares three full pipelines end-to-end:
  1. current production-equivalent: fixed old jesup_translate, Monroe=rain-only
  2. routed Monroe + still the OLD fixed jesup_translate (routed_monroe_model.py's partial result)
  3. routed Monroe + a freshly refit, per-k jesup_translate (this file's new piece)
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

def harney_feats(d, k):
    v, v1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (v, v1, tb, fb, tl, fl): return None
    return [v, v - v1, tb, fb, tl, fl]

def monroe_feats(d, k, use_harney):
    v, v1 = monroe.get(d), monroe.get(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (v, v1, tb, fb, tl, fl): return None
    xs = [v, v - v1, tb, fb, tl, fl]
    if use_harney:
        hv, hv1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
        if hv is None or hv1 is None: return None
        xs += [hv, hv - hv1]
    return xs

def fit_ahead(feat_fn, target_series, dates, k):
    X, Y = [], []
    for d in dates:
        xs = feat_fn(d, k)
        target = target_series.get(d + datetime.timedelta(days=k))
        if xs is None or target is None: continue
        X.append(xs); Y.append(target)
    if len(X) < 50: return None
    return fit_ols(X, Y)

def predict_ahead(beta, feat_fn, d, k):
    xs = feat_fn(d, k)
    if xs is None: return None
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate_OLD(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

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

train_dates_2022 = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

def fit_translate(dates, k, beta_h, beta_m, mfeat):
    """Refit JB0..JBI directly on (forecast_h, forecast_m) -> actual Jesup pairs for THIS k."""
    X, Y = [], []
    for d in dates:
        h = predict_ahead(beta_h, harney_feats, d, k)
        m = predict_ahead(beta_m, mfeat, d, k)
        target = jesup.get(d + datetime.timedelta(days=k))
        if h is None or m is None or target is None: continue
        X.append([h, m, h * m]); Y.append(target)
    if len(X) < 50: return None
    return fit_ols(X, Y)

def apply_translate(beta_t, h, m):
    return beta_t[0] + beta_t[1]*h + beta_t[2]*m + beta_t[3]*h*m

for K in (1, 2, 3, 5, 9):
    print(f'=========== K={K} ===========')
    for variant in ('old_translate_rain_only_monroe', 'old_translate_routed_monroe', 'refit_translate_routed_monroe'):
        use_harney = variant != 'old_translate_rain_only_monroe'
        refit = variant == 'refit_translate_routed_monroe'
        mfeat = lambda d, k: monroe_feats(d, k, use_harney)

        misses = []
        for date_str, lbl, win in events:
            peak_date = peak_dates[lbl]
            issue_date = peak_date - datetime.timedelta(days=K)
            train = [d for d in all_dates if d.year != peak_date.year]
            beta_h = fit_ahead(harney_feats, harney, train, K)
            beta_m = fit_ahead(mfeat, monroe, train, K)
            if beta_h is None or beta_m is None:
                continue
            beta_t = fit_translate(train, K, beta_h, beta_m, mfeat) if refit else None
            h = predict_ahead(beta_h, harney_feats, issue_date, K)
            m = predict_ahead(beta_m, mfeat, issue_date, K)
            if h is None or m is None:
                continue
            pred = apply_translate(beta_t, h, m) if refit else jesup_translate_OLD(h, m)
            misses.append((lbl, jesup[peak_date] - pred))

        beta_h = fit_ahead(harney_feats, harney, train_dates_2022, K)
        beta_m = fit_ahead(mfeat, monroe, train_dates_2022, K)
        beta_t = fit_translate(train_dates_2022, K, beta_h, beta_m, mfeat) if refit else None
        errs_j = []
        for d in test2022:
            actual_j = jesup.get(d + datetime.timedelta(days=K))
            h = predict_ahead(beta_h, harney_feats, d, K)
            m = predict_ahead(beta_m, mfeat, d, K)
            if h is None or m is None or actual_j is None: continue
            pred = apply_translate(beta_t, h, m) if refit else jesup_translate_OLD(h, m)
            errs_j.append(actual_j - pred)
        rmse_j = (sum(e*e for e in errs_j)/len(errs_j))**0.5 if errs_j else float('nan')
        mean_abs = sum(abs(mi) for _, mi in misses)/len(misses) if misses else float('nan')
        miss_str = '  '.join(f'{lbl}={mi:+.2f}' for lbl, mi in misses)
        print(f'  {variant:<32} Jesup-RMSE={rmse_j:.3f}  mean|miss|={mean_abs:.3f}')
        print(f'      [{miss_str}]')
    print()
