"""The routing POC (harney_monroe_routing_poc.py) found something structurally important: Harney
discharge routed through a simple ARX(1,1)/Muskingum-equivalent model explains Monroe discharge
with R2=0.98 (vs R2=0.89 for naive same-day pairing, and even beating pure Monroe persistence,
R2=0.979). But checking every k-day-ahead Monroe regression used throughout this project
(new_station_test.py, milton_fix_test.py, basin_reshape_hinge_test.py, etc.) - NONE of them use
Harney as a feature at all. Monroe and Harney are fit as two fully independent rain-driven
regressions and only combined at the very end, same-day, via the fixed jesup_translate polynomial.
That's real, validated upstream information (Harney leads Monroe by ~4.8 days per the routing fit)
sitting completely unused in the k-day-ahead forecast itself.

This builds the natural next increment: ADD Harney(t) and Harney's trend as extra features to the
existing Monroe(t+k) basin+local rain regression (not replacing anything - purely additive), and
checks k=1,2,3,5,9 with the project's standard honest methodology (leave-storm-year-out event
misses + leave-2022-out general RMSE) to see whether this closes any of the gap, and whether it
propagates through to better end-to-end Jesup predictions via the existing jesup_translate step.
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

def harney_features(series_is_harney, d, use_harney):
    """Shared feature builder for Harney OR Monroe; use_harney only applies to Monroe's fit."""
    pass

def monroe_feats(d, k, use_harney):
    v, v1 = monroe.get(d), monroe.get(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (v, v1, tb, fb, tl, fl):
        return None
    xs = [v, v - v1, tb, fb, tl, fl]
    if use_harney:
        hv, hv1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
        if hv is None or hv1 is None:
            return None
        xs += [hv, hv - hv1]
    return xs

def harney_feats(d, k):
    v, v1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (v, v1, tb, fb, tl, fl):
        return None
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

def predict_ahead(beta, feat_fn, d, k):
    xs = feat_fn(d, k)
    if xs is None: return None
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate(h, m):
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

for K in (1, 2, 3, 5, 9):
    print(f'=========== K={K} ===========')
    for use_harney, mode_label in [(False, 'Monroe: rain-only (current production)'),
                                    (True,  'Monroe: rain + routed Harney (new)')]:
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
            h = predict_ahead(beta_h, harney_feats, issue_date, K)
            m = predict_ahead(beta_m, mfeat, issue_date, K)
            if h is None or m is None:
                continue
            pred = jesup_translate(h, m)
            misses.append((lbl, jesup[peak_date] - pred))
        beta_h = fit_ahead(harney_feats, harney, train_dates_2022, K)
        beta_m = fit_ahead(mfeat, monroe, train_dates_2022, K)
        errs_j, errs_m = [], []
        for d in test2022:
            actual_j = jesup.get(d + datetime.timedelta(days=K))
            actual_m = monroe.get(d + datetime.timedelta(days=K))
            h = predict_ahead(beta_h, harney_feats, d, K)
            m = predict_ahead(beta_m, mfeat, d, K)
            if h is not None and m is not None and actual_j is not None:
                errs_j.append(actual_j - jesup_translate(h, m))
            if m is not None and actual_m is not None:
                errs_m.append(actual_m - m)
        rmse_j = (sum(e*e for e in errs_j)/len(errs_j))**0.5 if errs_j else float('nan')
        rmse_m = (sum(e*e for e in errs_m)/len(errs_m))**0.5 if errs_m else float('nan')
        mean_abs = sum(abs(mi) for _, mi in misses)/len(misses) if misses else float('nan')
        miss_str = '  '.join(f'{lbl}={mi:+.2f}' for lbl, mi in misses)
        print(f'  {mode_label:<42} Monroe-only-RMSE={rmse_m:.3f}  Jesup-RMSE={rmse_j:.3f}  mean|miss|={mean_abs:.3f}')
        print(f'      [{miss_str}]')
    print()
