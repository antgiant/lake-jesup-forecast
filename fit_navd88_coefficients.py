"""
Refit predict_jesup_crest.py's core BETA0/BETA_HARNEY/BETA_MONROE/BETA_INTERACTION onto NAVD88
inputs, per the user's explicit request to migrate the whole project off USGS's unlabeled native
gage datum. Feasibility was confirmed first (check_hm_offset_stability.py): native minus NAVD88
is an EXACT constant for both gauges across all 15 years checked (2011-2026) - Harney 1.300 ft,
Monroe 0.950 ft, zero variance - so this is a pure, lossless unit conversion, not a refit that
needs to drop any of the 28 years of training history (USGS's NAVD88-labeled parameter, 63160,
only exists from 2010 onward, which would otherwise mean losing Fay 2008's calibration data).

Sanity check built in: first refits on NATIVE values and confirms it reproduces the existing
hardcoded constants (validates this script's data loading/fitting matches the original), THEN
refits on NAVD88-shifted values (harney-1.300, monroe-0.950; jesup unchanged - SJRWMD's Jesup
telemetry already reports in NAVD88, confirmed separately via check_navd88_peaks.py) to get the
new constants.
"""
import csv, datetime

HARNEY_OFFSET = 1.300  # native = NAVD88 + offset, i.e. NAVD88 = native - offset
MONROE_OFFSET = 0.950
EXCLUDE_YEAR = 2022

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

def fit(h_shift, m_shift, label):
    dates = sorted(d for d in jesup if d in harney and d in monroe and d.year != EXCLUDE_YEAR)
    X, Y = [], []
    for d in dates:
        h = harney[d] - h_shift
        m = monroe[d] - m_shift
        X.append([h, m, h * m])
        Y.append(jesup[d])
    beta = fit_ols(X, Y)
    # training RMSE (same convention as NORMAL_RMSE's own definition)
    resid2 = 0.0
    for xs, y in zip(X, Y):
        pred = beta[0] + beta[1] * xs[0] + beta[2] * xs[1] + beta[3] * xs[0] * xs[1]
        resid2 += (pred - y) ** 2
    rmse = (resid2 / len(Y)) ** 0.5
    print(f'{label}: n={len(Y)}')
    print(f'  BETA0={beta[0]!r}, BETA_HARNEY={beta[1]!r}, BETA_MONROE={beta[2]!r}, BETA_INTERACTION={beta[3]!r}')
    print(f'  train RMSE={rmse:.6f} ft')
    return beta, rmse

print('--- sanity check: refit on NATIVE values, should reproduce existing hardcoded constants ---')
fit(0.0, 0.0, 'native (sanity check)')
print('  (existing hardcoded: BETA0=-0.9848785615008423, BETA_HARNEY=0.24632744874944187,')
print('   BETA_MONROE=0.641794036004464, BETA_INTERACTION=0.009228700176811976, train RMSE=0.155)')

print('\n--- NAVD88 refit ---')
fit(HARNEY_OFFSET, MONROE_OFFSET, 'NAVD88')
