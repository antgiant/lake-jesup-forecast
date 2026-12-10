"""Does adding an actual soil-dryness/drought index improve the Soldier Creek first-pass model
from soldier_creek_rain_test.py? Uses NOAA NCEI's monthly Palmer Drought Severity Index (PDSI) for
Florida Climate Division 03 (North Central - covers Seminole County/Soldier Creek's watershed),
not a rainfall-sum proxy - a real antecedent-soil-moisture measure, to directly test the "soil
dryness affects runoff" claim rather than just approximate it.

Same honest backtest discipline as before: OLS (solve_linear/fit_ols, this project's standard
convention), trained on 1996-2020, tested on 2021-2026 (includes Ian/Nicole/Milton). Compares
three feature sets head-to-head so the marginal value of PDSI is visible, not just asserted:
  A. level + trend + rain14                      (soldier_creek_rain_test.py's original)
  B. A + PDSI                                      (does the drought index add signal on its own)
  C. A + PDSI + rain14*PDSI interaction            (does rain matter MORE when PDSI says wet already)
"""
import csv, datetime
import data_store as ds
import predict_jesup_crest as p1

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

# --- PDSI, FL climate division 03 (North Central - covers Seminole County), monthly ---
print('Fetching NOAA climate-division PDSI...')
pdsi = ds.pdsi_fl03()
print(f'  {len(pdsi)} months of PDSI (FL division 03)')

# --- Soldier Creek gage height ---
print('Fetching Soldier Creek daily gage height (1996-2026)...')
soldier = p1.fetch_usgs_dv_series('02234384', '00065', '1996-01-01')
print(f'  {len(soldier)} days')

rain = {}
with open('sfb_daily.csv') as f:
    for row in csv.DictReader(f):
        try:
            rain[datetime.date.fromisoformat(row['day'])] = float(row['precip_in'])
        except (ValueError, KeyError):
            continue

def trailing_rain(d, days=14):
    total, any_data = 0.0, False
    for k in range(days):
        v = rain.get(d - datetime.timedelta(days=k))
        if v is not None:
            total += v; any_data = True
    return total if any_data else None

TRAIN_END = datetime.date(2020, 12, 31)
all_dates = sorted(soldier)

FEATURE_SETS = {
    'A: level+trend+rain14':        lambda lvl0, trend, r14, p: [lvl0, trend, r14],
    'B: + PDSI':                    lambda lvl0, trend, r14, p: [lvl0, trend, r14, p],
    'C: + PDSI + rain*PDSI':        lambda lvl0, trend, r14, p: [lvl0, trend, r14, p, r14 * p],
}

for lead in (1, 3, 7):
    rows = []
    for d in all_dates:
        lvl0 = soldier.get(d)
        lvl_prev = soldier.get(d - datetime.timedelta(days=1))
        r14 = trailing_rain(d)
        p = pdsi.get((d.year, d.month))
        target_d = d + datetime.timedelta(days=lead)
        lvl_future = soldier.get(target_d)
        if None in (lvl0, lvl_prev, r14, p, lvl_future):
            continue
        trend = lvl0 - lvl_prev
        rows.append((d, lvl0, trend, r14, p, lvl_future))

    train = [r for r in rows if r[0] <= TRAIN_END]
    test = [r for r in rows if r[0] > TRAIN_END]

    print(f'\n=== {lead}-day-ahead, n_train={len(train)} n_test={len(test)} ===')
    persist_rmse = (sum((r[1] - r[5]) ** 2 for r in test) / len(test)) ** 0.5
    print(f'  naive "no change" baseline RMSE: {persist_rmse:.3f} ft')
    for name, feat_fn in FEATURE_SETS.items():
        X_train = [feat_fn(r[1], r[2], r[3], r[4]) for r in train]
        Y_train = [r[5] for r in train]
        beta = fit_ols(X_train, Y_train)
        errs = []
        for r in test:
            xs = feat_fn(r[1], r[2], r[3], r[4])
            errs.append((predict(beta, xs) - r[5]) ** 2)
        rmse = (sum(errs) / len(errs)) ** 0.5
        improvement = (1 - rmse / persist_rmse) * 100
        pdsi_coef = f'  pdsi_coef={beta[3]:+.4f}' if len(beta) > 3 else ''
        print(f'  {name:28s} RMSE={rmse:.4f} ft   vs naive: {improvement:+.1f}%{pdsi_coef}')
