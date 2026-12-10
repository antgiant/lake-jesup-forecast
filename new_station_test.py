"""Test whether DED (DeLand), ORL (Orlando Executive), or TIX (Titusville) - all found sitting
on/near the Harney/Monroe drainage basin boundary via NLDI basin polygons, none currently used -
improve on the existing SFB (Sanford) LOCAL_STATION feature in predict_jesup_crest.py's
basin+local rain architecture. Exact same methodology as milton_fix_test.py/multi_station_fix.py
(leave-storm-year-out, K=9 lead, same jesup_translate coefficients) so results are directly
comparable to the documented 0.659 -> 0.430 ft Sanford-addition win.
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
ded = load_daily_precip('ded_daily.csv')
orl = load_daily_precip('orl_daily.csv')
tix = load_daily_precip('tix_daily.csv')

# Production area-weighted basin average (MLB 0.3, VRB 0.5, XMR 0.2) - same weights as
# predict_jesup_crest.py's UPPER_BASIN_STATIONS, not the simplified max() in milton_fix_test.py.
UPPER_BASIN_STATIONS = {'MLB': 0.3, 'VRB': 0.5, 'XMR': 0.2}
_per_station = {'MLB': mlb, 'VRB': vrb, 'XMR': xmr}
basin_rain = {}
for d in set(mlb) | set(vrb) | set(xmr):
    wsum, vsum = 0.0, 0.0
    for name, series in _per_station.items():
        if d in series:
            w = UPPER_BASIN_STATIONS[name]
            wsum += w; vsum += w * series[d]
    if wsum > 0:
        basin_rain[d] = vsum / wsum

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

def fit_ahead(series, local_rain, dates, k):
    """Features: v, v-v1, trailing_basin, future_basin, trailing_local, future_local - the
    production basin+local architecture, basin and local kept as SEPARATE features."""
    X, Y = [], []
    for d in dates:
        v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
        target = series.get(d + datetime.timedelta(days=k))
        tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
        tl, fl = trailing_sum(local_rain, d), future_sum(local_rain, d, k)
        if None in (v, v1, target, tb, fb, tl, fl):
            continue
        X.append([v, v - v1, tb, fb, tl, fl]); Y.append(target)
    if len(X) < 20:
        return None
    ncol = len(X[0]) + 1
    ATA = [[0.0] * ncol for _ in range(ncol)]
    ATb = [0.0] * ncol
    for xs, y in zip(X, Y):
        row = [1.0] + xs
        for i in range(ncol):
            ATb[i] += row[i] * y
            for j_ in range(ncol): ATA[i][j_] += row[i] * row[j_]
    return solve_linear(ATA, ATb)

def predict_ahead(beta, series, local_rain, d, k):
    v, v1 = series.get(d), series.get(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    tl, fl = trailing_sum(local_rain, d), future_sum(local_rain, d, k)
    if None in (v, v1, tb, fb, tl, fl):
        return None
    xs = [v, v - v1, tb, fb, tl, fl]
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

CANDIDATES = [
    ('SFB only (current production)', sfb),
    ('DED (DeLand)', ded),
    ('ORL (Orlando Exec)', orl),
    ('TIX (Titusville)', tix),
    ('max(SFB, DED)', {d: max(v for v in (sfb.get(d), ded.get(d)) if v is not None)
                        for d in set(sfb) | set(ded)
                        if sfb.get(d) is not None or ded.get(d) is not None}),
    ('max(SFB, ORL, TIX, DED)', {
        d: max(v for v in (sfb.get(d), orl.get(d), tix.get(d), ded.get(d)) if v is not None)
        for d in set(sfb) | set(orl) | set(tix) | set(ded)
        if any(s.get(d) is not None for s in (sfb, orl, tix, ded))}),
]

for name, local_rain in CANDIDATES:
    print(f'=== local-rain source: {name} ===')
    misses = []
    for date_str, label, win in events:
        peak_date = peak_dates[label]
        issue_date = peak_date - datetime.timedelta(days=K)
        train = [d for d in all_dates if d.year != peak_date.year]
        beta_h = fit_ahead(harney, local_rain, train, K)
        beta_m = fit_ahead(monroe, local_rain, train, K)
        if beta_h is None or beta_m is None:
            print(f'  {label:<18} insufficient training data'); continue
        h = predict_ahead(beta_h, harney, local_rain, issue_date, K)
        m = predict_ahead(beta_m, monroe, local_rain, issue_date, K)
        if h is None or m is None:
            print(f'  {label:<18} missing data (station likely not reporting yet)')
            continue
        pred = jesup_translate(h, m)
        miss = jesup[peak_date] - pred
        misses.append(miss)
        print(f'  {label:<18} actual={jesup[peak_date]:.2f}  pred={pred:.2f}  miss={miss:+.2f}')
    if misses:
        mean_abs = sum(abs(m) for m in misses) / len(misses)
        print(f'  mean|miss| over {len(misses)} events = {mean_abs:.3f}')
    print()

print('=== General-conditions RMSE check (2022 backtest, k=9) ===')
train_dates = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]
for name, local_rain in CANDIDATES:
    beta_h = fit_ahead(harney, local_rain, train_dates, K)
    beta_m = fit_ahead(monroe, local_rain, train_dates, K)
    if beta_h is None or beta_m is None:
        print(f'{name}: insufficient training data'); continue
    errs = []
    for d in test2022:
        actual = jesup.get(d + datetime.timedelta(days=K))
        if actual is None: continue
        h = predict_ahead(beta_h, harney, local_rain, d, K)
        m = predict_ahead(beta_m, monroe, local_rain, d, K)
        if h is None or m is None: continue
        errs.append(actual - jesup_translate(h, m))
    if not errs:
        print(f'{name}: no valid test days'); continue
    rmse = (sum(e*e for e in errs)/len(errs))**0.5
    print(f'{name}: RMSE={rmse:.3f}  n={len(errs)}')
