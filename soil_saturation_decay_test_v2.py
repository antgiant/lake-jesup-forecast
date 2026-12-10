"""v2 of soil_saturation_decay_test.py - same saturating-dampening hypothesis
(effective_rain = rain3 * (1 - alpha*dryness*exp(-rain5/tau))), but using NASA POWER's daily
GWETROOT (root-zone soil wetness, 0-1 fraction, MERRA-2-derived, no auth, 1996-present) instead of
monthly PDSI as the antecedent-moisture signal. v1's negative result was diagnosed as a resolution
mismatch (PDSI can't move within a storm); this tests whether a genuinely daily soil-moisture
signal changes the answer. dryness = 1 - GWETROOT (0=saturated, 1=bone dry), so it varies day to
day through an event, unlike PDSI.

Same honest discipline as v1: alpha/tau chosen on a 2016-2020 validation slice carved out of
training, scored once on the true 2021-2026 holdout.
"""
import csv, datetime, json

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

print('Loading NASA POWER daily root-zone soil wetness...')
_raw = json.load(open('nasa_power_soilmoisture_full.json'))['properties']['parameter']['GWETROOT']
gwetroot = {}
for k, v in _raw.items():
    if v == -999.0: continue
    gwetroot[datetime.date(int(k[:4]), int(k[4:6]), int(k[6:8]))] = v

def load_rain(path):
    out = {}
    with open(path) as f:
        for row in csv.DictReader(f):
            try: out[datetime.date.fromisoformat(row['day'])] = float(row['precip_in'])
            except (ValueError, KeyError): continue
    return out

mlb, vrb, xmr = load_rain('mlb_daily_correct.csv'), load_rain('vrb_daily.csv'), load_rain('xmr_daily.csv')
sfb = load_rain('sfb_daily.csv')
UPPER_BASIN = {'MLB': (mlb, 0.3), 'VRB': (vrb, 0.5), 'XMR': (xmr, 0.2)}

def basin_rain_on(d):
    wsum, vsum = 0.0, 0.0
    for series, w in UPPER_BASIN.values():
        v = series.get(d)
        if v is not None: wsum += w; vsum += w * v
    return vsum / wsum if wsum else None

def trailing(get_fn, d, days):
    total, any_data = 0.0, False
    for k in range(days):
        v = get_fn(d - datetime.timedelta(days=k))
        if v is not None: total += v; any_data = True
    return total if any_data else None

jesup, harney = {}, {}
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        d = datetime.date.fromisoformat(row['date'])
        if row['jesup_water_level_ft']: jesup[d] = float(row['jesup_water_level_ft'])
        if row['harney_gage_height_ft']: harney[d] = float(row['harney_gage_height_ft']) - 1.300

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

monroe = {d: v - 0.950 for d, v in load_dv_simple('monroe_dv.rdb').items()}

VALID_END, TRAIN_END = datetime.date(2015, 12, 31), datetime.date(2020, 12, 31)

TARGETS = {
    'Harney (river)': (harney, basin_rain_on),
    'Monroe (river)': (monroe, basin_rain_on),
    'Jesup (lake)':   (jesup, lambda d: sfb.get(d)),
}

ALPHAS = [0.1, 0.2, 0.3, 0.5, 0.7, 1.0]
TAUS = [0.5, 1.0, 2.0, 3.0, 5.0]

for name, (series, rain_fn) in TARGETS.items():
    print(f'\n{"="*72}\n{name}\n{"="*72}')
    all_dates = sorted(series)
    for lead in (1, 3):
        rows = []
        for d in all_dates:
            lvl0, lvl_prev = series.get(d), series.get(d - datetime.timedelta(days=1))
            r3 = trailing(rain_fn, d, 3)
            r5 = trailing(rain_fn, d, 5)
            wet = gwetroot.get(d)
            target_d = d + datetime.timedelta(days=lead)
            lvl_future = series.get(target_d)
            if None in (lvl0, lvl_prev, r3, r5, wet, lvl_future):
                continue
            trend = lvl0 - lvl_prev
            dryness = 1.0 - wet  # 0 = saturated, 1 = bone dry
            rows.append((d, lvl0, trend, r3, r5, dryness, wet, lvl_future))

        fit_rows = [r for r in rows if r[0] <= VALID_END]
        val_rows = [r for r in rows if VALID_END < r[0] <= TRAIN_END]
        train_rows = [r for r in rows if r[0] <= TRAIN_END]
        test_rows = [r for r in rows if r[0] > TRAIN_END]
        if len(fit_rows) < 200 or len(val_rows) < 50 or len(test_rows) < 50:
            print(f'  lead={lead}: insufficient data, skipping'); continue

        def feats_plain(r): return [r[1], r[2], r[3]]
        def feats_linear_int(r): return [r[1], r[2], r[3], r[6], r[3]*r[6]]
        def feats_decay(r, alpha, tau):
            damping = min(0.95, alpha * r[5] * pow(2.718281828, -r[4] / tau))
            eff = r[3] * (1.0 - damping)
            return [r[1], r[2], eff]

        def eval_on(beta, rows_, feat_fn):
            errs = [(predict(beta, feat_fn(r)) - r[7]) ** 2 for r in rows_]
            return (sum(errs) / len(errs)) ** 0.5

        persist_rmse = (sum((r[1] - r[7]) ** 2 for r in test_rows) / len(test_rows)) ** 0.5

        beta_plain = fit_ols([feats_plain(r) for r in train_rows], [r[7] for r in train_rows])
        rmse_plain = eval_on(beta_plain, test_rows, feats_plain)

        beta_lin = fit_ols([feats_linear_int(r) for r in train_rows], [r[7] for r in train_rows])
        rmse_lin = eval_on(beta_lin, test_rows, feats_linear_int)

        best = None
        for alpha in ALPHAS:
            for tau in TAUS:
                ff = lambda r, a=alpha, t=tau: feats_decay(r, a, t)
                beta_v = fit_ols([ff(r) for r in fit_rows], [r[7] for r in fit_rows])
                val_rmse = eval_on(beta_v, val_rows, ff)
                if best is None or val_rmse < best[0]:
                    best = (val_rmse, alpha, tau)
        _, best_alpha, best_tau = best
        ff_final = lambda r: feats_decay(r, best_alpha, best_tau)
        beta_decay = fit_ols([ff_final(r) for r in train_rows], [r[7] for r in train_rows])
        rmse_decay = eval_on(beta_decay, test_rows, ff_final)

        print(f'\n  --- lead={lead} day(s), n_train={len(train_rows)} n_test={len(test_rows)} ---')
        print(f'  naive persistence RMSE:         {persist_rmse:.4f} ft')
        print(f'  plain rain (no moisture) RMSE:  {rmse_plain:.4f} ft')
        print(f'  linear rain*wetness RMSE:       {rmse_lin:.4f} ft')
        print(f'  saturating-decay RMSE:          {rmse_decay:.4f} ft  '
              f'(best alpha={best_alpha}, tau={best_tau})')
        best_vs_plain = 'BETTER' if rmse_decay < rmse_plain else 'worse/no better'
        best_vs_lin = 'BETTER' if rmse_decay < rmse_lin else 'worse/no better'
        print(f'  => decay model vs plain: {best_vs_plain}; vs linear interaction: {best_vs_lin}')
