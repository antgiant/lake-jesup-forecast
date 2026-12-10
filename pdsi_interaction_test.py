"""Does soil dryness (PDSI) blunt or enhance the INITIAL rain hit on the river gauges (Harney,
Monroe) and the lake itself (Jesup)? Follow-up to soldier_creek_pdsi_test.py, which found PDSI
added almost nothing overall - this instead isolates the specific question: does the rain
coefficient's SIZE change depending on antecedent soil moisture?

Model per target: level(t+lead) = b0 + b1*level(t) + b2*trend + b3*rain3 + b4*PDSI
                                   + b5*(rain3 * PDSI)
b5 is the answer: positive => rain matters MORE when PDSI is already wet (i.e. DRY soil BLUNTS
the hit - the classic curve-number mechanism). Negative => rain matters more when PDSI is dry
(dry soil ENHANCES the hit - the opposite of the classic mechanism).

rain3 (a 3-day trailing sum, not 14) is deliberately short - to actually capture "the initial hit"
rather than smoothing it away, which is what happened with the 14-day window in the Soldier Creek
test. Harney/Monroe use this project's own established upper-basin rain aggregate (MLB/VRB/XMR,
weighted 0.3/0.5/0.2, same as predict_jesup_crest.py's rainfall-informed path); Jesup uses its own
local SFB rain, same convention Personal 2.0 uses for Jesup's own local-basin term.

Same honest backtest discipline as every other test in this project: OLS, trained 1996-2020,
tested 2021-2026 (includes Ian/Nicole/Milton).
"""
import csv, datetime
import data_store as ds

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

def predict(beta, xs):
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

print('Fetching PDSI (FL climate division 03)...')
pdsi = ds.pdsi_fl03()

def load_rain(path):
    out = {}
    with open(path) as f:
        for row in csv.DictReader(f):
            try:
                out[datetime.date.fromisoformat(row['day'])] = float(row['precip_in'])
            except (ValueError, KeyError):
                continue
    return out

mlb, vrb, xmr = load_rain('mlb_daily_correct.csv'), load_rain('vrb_daily.csv'), load_rain('xmr_daily.csv')
sfb = load_rain('sfb_daily.csv')

UPPER_BASIN = {'MLB': (mlb, 0.3), 'VRB': (vrb, 0.5), 'XMR': (xmr, 0.2)}

def basin_rain_on(d):
    wsum, vsum = 0.0, 0.0
    for series, w in UPPER_BASIN.values():
        v = series.get(d)
        if v is not None:
            wsum += w; vsum += w * v
    return vsum / wsum if wsum else None

def trailing(get_fn, d, days=3):
    total, any_data = 0.0, False
    for k in range(days):
        v = get_fn(d - datetime.timedelta(days=k))
        if v is not None:
            total += v; any_data = True
    return total if any_data else None

print('Loading Jesup/Harney/Monroe daily levels...')
jesup, harney = {}, {}
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        d = datetime.date.fromisoformat(row['date'])
        if row['jesup_water_level_ft']:
            jesup[d] = float(row['jesup_water_level_ft'])
        if row['harney_gage_height_ft']:
            harney[d] = float(row['harney_gage_height_ft']) - 1.300  # NAVD88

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

monroe_native = load_dv_simple('monroe_dv.rdb')
monroe = {d: v - 0.950 for d, v in monroe_native.items()}  # NAVD88

TRAIN_END = datetime.date(2020, 12, 31)

TARGETS = {
    'Harney (river)': (harney, basin_rain_on),
    'Monroe (river)': (monroe, basin_rain_on),
    'Jesup (lake)':   (jesup, lambda d: sfb.get(d)),
}

for name, (series, rain_fn) in TARGETS.items():
    print(f'\n{"="*70}\n{name}\n{"="*70}')
    all_dates = sorted(series)
    for lead in (1, 3):
        rows = []
        for d in all_dates:
            lvl0 = series.get(d)
            lvl_prev = series.get(d - datetime.timedelta(days=1))
            r3 = trailing(rain_fn, d, days=3)
            p = pdsi.get((d.year, d.month))
            target_d = d + datetime.timedelta(days=lead)
            lvl_future = series.get(target_d)
            if None in (lvl0, lvl_prev, r3, p, lvl_future):
                continue
            trend = lvl0 - lvl_prev
            rows.append((d, lvl0, trend, r3, p, lvl_future))

        train = [r for r in rows if r[0] <= TRAIN_END]
        test = [r for r in rows if r[0] > TRAIN_END]
        if len(train) < 100 or len(test) < 50:
            print(f'  lead={lead}: insufficient data (train={len(train)} test={len(test)}), skipping')
            continue

        persist_rmse = (sum((r[1] - r[5]) ** 2 for r in test) / len(test)) ** 0.5

        def fit_and_eval(feat_fn):
            X = [feat_fn(r[1], r[2], r[3], r[4]) for r in train]
            Y = [r[5] for r in train]
            beta = fit_ols(X, Y)
            errs = [(predict(beta, feat_fn(r[1], r[2], r[3], r[4])) - r[5]) ** 2 for r in test]
            rmse = (sum(errs) / len(errs)) ** 0.5
            return beta, rmse

        beta_no_int, rmse_no_int = fit_and_eval(lambda l, t, r, p: [l, t, r, p])
        beta_int, rmse_int = fit_and_eval(lambda l, t, r, p: [l, t, r, p, r * p])

        print(f'\n  --- lead={lead} day(s), n_train={len(train)} n_test={len(test)} ---')
        print(f'  naive persistence RMSE:        {persist_rmse:.4f} ft')
        print(f'  no interaction  RMSE:           {rmse_no_int:.4f} ft  (rain_coef={beta_no_int[3]:+.4f})')
        print(f'  WITH rain*PDSI  RMSE:           {rmse_int:.4f} ft  '
              f'(rain_coef={beta_int[3]:+.4f}  pdsi_coef={beta_int[4]:+.4f}  '
              f'interaction_coef={beta_int[5]:+.5f})')
        direction = 'DRY SOIL BLUNTS the hit (classic mechanism)' if beta_int[5] > 0 else \
                    'DRY SOIL ENHANCES the hit (opposite of classic mechanism)'
        print(f'  => interaction sign says: {direction}')
