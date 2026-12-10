"""First-pass check: how well does this project's EXISTING rain data (SFB/Sanford ASOS, already
used as LOCAL_STATION for Jesup's own local-basin rain in predict_jesup_personal2.py) explain/
predict Soldier Creek's own gage height? Same OLS-by-hand convention as the rest of this project
(bake_coefficients.py's solve_linear/fit_ols, verbatim).

Honest backtest, not a training-fit number: train on 1996-2020, test on 2021-2026 (an actual
out-of-sample stretch that includes Ian/Nicole 2022 and Milton 2024) - and compared against a
trivial "no change" persistence baseline, so the rain signal's real marginal value is visible.
"""
import csv, datetime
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

# --- Load Soldier Creek gage height, full record available via USGS dv service ---
print('Fetching Soldier Creek daily gage height (1996-2026)...')
soldier = p1.fetch_usgs_dv_series('02234384', '00065', '1996-01-01')
print(f'  {len(soldier)} days of Soldier Creek gage height')

# --- Load SFB (Sanford) daily rain, already in this project ---
rain = {}
with open('sfb_daily.csv') as f:
    for row in csv.DictReader(f):
        try:
            rain[datetime.date.fromisoformat(row['day'])] = float(row['precip_in'])
        except (ValueError, KeyError):
            continue
print(f'  {len(rain)} days of SFB rainfall')

def trailing_rain(d, days=14):
    total, any_data = 0.0, False
    for k in range(days):
        v = rain.get(d - datetime.timedelta(days=k))
        if v is not None:
            total += v; any_data = True
    return total if any_data else None

TRAIN_END = datetime.date(2020, 12, 31)
all_dates = sorted(soldier)

for lead, rain_window in ((1, 14), (3, 14), (7, 14), (1, 3), (3, 3), (7, 3)):
    rows = []
    for d in all_dates:
        lvl0 = soldier.get(d)
        lvl_prev = soldier.get(d - datetime.timedelta(days=1))
        r14 = trailing_rain(d, days=rain_window)
        target_d = d + datetime.timedelta(days=lead)
        lvl_future = soldier.get(target_d)
        if None in (lvl0, lvl_prev, r14, lvl_future):
            continue
        trend = lvl0 - lvl_prev
        rows.append((d, lvl0, trend, r14, lvl_future))

    train = [r for r in rows if r[0] <= TRAIN_END]
    test = [r for r in rows if r[0] > TRAIN_END]

    X_train = [[r[1], r[2], r[3]] for r in train]
    Y_train = [r[4] for r in train]
    beta = fit_ols(X_train, Y_train)

    def rmse(rows_subset, use_model):
        errs = []
        for r in rows_subset:
            _, lvl0, trend, r14, lvl_future = r
            pred = predict(beta, [lvl0, trend, r14]) if use_model else lvl0  # persistence = "no change"
            errs.append((pred - lvl_future) ** 2)
        return (sum(errs) / len(errs)) ** 0.5

    def r_squared(rows_subset):
        actual = [r[4] for r in rows_subset]
        mean_a = sum(actual) / len(actual)
        ss_tot = sum((a - mean_a) ** 2 for a in actual)
        ss_res = sum((predict(beta, [r[1], r[2], r[3]]) - r[4]) ** 2 for r in rows_subset)
        return 1 - ss_res / ss_tot if ss_tot else float('nan')

    model_rmse = rmse(test, True)
    persist_rmse = rmse(test, False)
    r2 = r_squared(test)
    print(f'\n=== {lead}-day-ahead, {rain_window}-day rain window, test={len(test)} days (2021-2026) ===')
    print(f'  coefficients: intercept={beta[0]:.3f} lvl0={beta[1]:.3f} trend={beta[2]:.3f} rain{rain_window}={beta[3]:.4f}')
    print(f'  rain+persistence model RMSE: {model_rmse:.3f} ft   (R^2 out-of-sample: {r2:.3f})')
    print(f'  naive "no change" baseline RMSE: {persist_rmse:.3f} ft')
    print(f'  improvement over naive baseline: {(1 - model_rmse/persist_rmse)*100:+.1f}%')
