"""Hypothesis (user): very high rainfall/water events change the basin's effective shape - e.g.
floodplain/marsh overtopping connects additional flow paths or storage once the river crosses some
high stage, so the rain-to-rise relationship may not stay linear at the extremes. Testable as: does
a hinge interaction term - future_basin_rain * max(0, current_level - threshold) - added to the
production basin+local architecture, improve fit specifically at high water without hurting normal
days? A positive coefficient means response to future rain GROWS once already high (more connected
area / less channel capacity to carry it away); negative means the floodplain is acting as extra
storage that ATTENUATES the rise once it floods (classic flood-routing effect).

Threshold picked honestly via a within-training validation slice (2016-2020, carved out of the
1996-2020 training set), never by looking at the true test year (2022) or the named-storm events.
Same basin+local feature architecture and jesup_translate coefficients as new_station_test.py, so
RMSE/miss numbers are directly comparable to that file's SFB-only baseline (mean|miss|=0.509,
Milton=+1.89, 2022 RMSE=0.441).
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

K = 9

def features(series, d, k, threshold):
    v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (v, v1, tb, fb, tl, fl):
        return None
    xs = [v, v - v1, tb, fb, tl, fl]
    if threshold is not None:
        hinge = max(0.0, v - threshold)
        xs.append(fb * hinge)
    return xs

def fit_ahead(series, dates, k, threshold):
    X, Y = [], []
    for d in dates:
        xs = features(series, d, k, threshold)
        target = series.get(d + datetime.timedelta(days=k))
        if xs is None or target is None: continue
        X.append(xs); Y.append(target)
    if len(X) < 50: return None
    return fit_ols(X, Y)

def predict_ahead(beta, series, d, k, threshold):
    xs = features(series, d, k, threshold)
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

VALID_START, TRAIN_END = datetime.date(2016, 1, 1), datetime.date(2020, 12, 31)
fit_dates = [d for d in all_dates if d.year <= 2015]
valid_dates = [d for d in all_dates if VALID_START <= d <= TRAIN_END]

# Pick threshold per series honestly: minimize 2016-2020 validation RMSE (fit on <=2015)
HARNEY_THRESHOLDS = [None, 5.0, 6.5, 7.75]
MONROE_THRESHOLDS = [None, 3.5, 4.3, 5.1]

def pick_threshold(series, candidates):
    best = None
    for th in candidates:
        beta = fit_ahead(series, fit_dates, K, th)
        if beta is None: continue
        errs = []
        for d in valid_dates:
            actual = series.get(d + datetime.timedelta(days=K))
            p = predict_ahead(beta, series, d, K, th)
            if actual is None or p is None: continue
            errs.append(actual - p)
        if not errs: continue
        rmse = (sum(e*e for e in errs)/len(errs))**0.5
        if best is None or rmse < best[0]:
            best = (rmse, th)
    return best

best_h = pick_threshold(harney, HARNEY_THRESHOLDS)
best_m = pick_threshold(monroe, MONROE_THRESHOLDS)
print(f'Harney: best threshold (by 2016-2020 validation) = {best_h[1]}  (val RMSE {best_h[0]:.4f})')
print(f'  all candidates: ' + ', '.join(f'{th}:{pick_threshold(harney,[th])[0]:.4f}' for th in HARNEY_THRESHOLDS))
print(f'Monroe: best threshold (by 2016-2020 validation) = {best_m[1]}  (val RMSE {best_m[0]:.4f})')
print(f'  all candidates: ' + ', '.join(f'{th}:{pick_threshold(monroe,[th])[0]:.4f}' for th in MONROE_THRESHOLDS))
print()

for label_variant, th_h, th_m in [('baseline (no hinge)', None, None),
                                   ('WITH basin-reshape hinge', best_h[1], best_m[1])]:
    print(f'=== {label_variant} (Harney th={th_h}, Monroe th={th_m}) ===')
    misses = []
    for date_str, lbl, win in events:
        peak_date = peak_dates[lbl]
        issue_date = peak_date - datetime.timedelta(days=K)
        train = [d for d in all_dates if d.year != peak_date.year]
        beta_h = fit_ahead(harney, train, K, th_h)
        beta_m = fit_ahead(monroe, train, K, th_m)
        if beta_h is None or beta_m is None:
            print(f'  {lbl:<18} insufficient training data'); continue
        h = predict_ahead(beta_h, harney, issue_date, K, th_h)
        m = predict_ahead(beta_m, monroe, issue_date, K, th_m)
        if h is None or m is None:
            print(f'  {lbl:<18} missing data'); continue
        pred = jesup_translate(h, m)
        miss = jesup[peak_date] - pred
        misses.append(miss)
        print(f'  {lbl:<18} actual={jesup[peak_date]:.2f}  pred={pred:.2f}  miss={miss:+.2f}')
    if misses:
        print(f'  mean|miss| = {sum(abs(x) for x in misses)/len(misses):.3f}')

    train_dates = [d for d in all_dates if d.year != 2022]
    test2022 = [d for d in all_dates if d.year == 2022]
    beta_h = fit_ahead(harney, train_dates, K, th_h)
    beta_m = fit_ahead(monroe, train_dates, K, th_m)
    errs = []
    for d in test2022:
        actual = jesup.get(d + datetime.timedelta(days=K))
        if actual is None: continue
        h = predict_ahead(beta_h, harney, d, K, th_h)
        m = predict_ahead(beta_m, monroe, d, K, th_m)
        if h is None or m is None: continue
        errs.append(actual - jesup_translate(h, m))
    if errs:
        rmse = (sum(e*e for e in errs)/len(errs))**0.5
        print(f'  general 2022 RMSE = {rmse:.3f}  n={len(errs)}')
    print()
