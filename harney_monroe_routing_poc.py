"""Proof of concept: explicit channel routing between Harney and Monroe, replacing the implicit
"treat them as two independently-fit regressions, combine same-day" approach used everywhere else
in this project. Motivated by jesup_translate_residual_check.py: the worst same-day Harney+Monroe
-> Jesup residuals were NOT concentrated at high water (ruling out a simple stage threshold) - a
signature much more consistent with TIMING/LAG mismatch than a magnitude nonlinearity.

Method: Muskingum routing is physically O(t) = C0*I(t) + C1*I(t-1) + C2*O(t-1) for a reach's
inflow I and outflow O (Harney's discharge is the real hydraulic input to the reach that becomes
Monroe's discharge a short time later). This is just a 3-term linear regression - no nonlinear
fitting needed - so this fits it directly via OLS and backs out the implied Muskingum K (travel
time) and X (attenuation/weighting) from the fitted C0/C1/C2, instead of assuming same-day pairing.

Step 1: does routed (lag-aware) Harney discharge explain Monroe discharge meaningfully better than
a naive same-day-only linear fit, or than Monroe's own persistence? (sets up whether routing is
worth building further).

Step 2: translate the routing fit back to GAGE HEIGHT terms (what jesup_translate actually uses)
and check whether using the ROUTED/lag-corrected Harney height (instead of raw same-day Harney
height) as Jesup's upstream input reduces the worst-case residuals identified earlier.
"""
import csv, datetime

def daily_mean_discharge(path):
    """Stream the 15-min IV file and average discharge_cfs per UTC calendar day."""
    sums, counts = {}, {}
    with open(path, newline='', encoding='utf-8') as f:
        r = csv.DictReader(f)
        for row in r:
            v = row.get('discharge_cfs')
            if not v:
                continue
            try:
                val = float(v)
            except ValueError:
                continue
            ts = row['timestamp_utc']
            d = datetime.date.fromisoformat(ts[:10])
            sums[d] = sums.get(d, 0.0) + val
            counts[d] = counts.get(d, 0) + 1
    return {d: sums[d] / counts[d] for d in sums}

def daily_mean_gage_height(path):
    sums, counts = {}, {}
    with open(path, newline='', encoding='utf-8') as f:
        r = csv.DictReader(f)
        for row in r:
            v = row.get('gage_height_ft')
            if not v:
                continue
            try:
                val = float(v)
            except ValueError:
                continue
            ts = row['timestamp_utc']
            d = datetime.date.fromisoformat(ts[:10])
            sums[d] = sums.get(d, 0.0) + val
            counts[d] = counts.get(d, 0) + 1
    return {d: sums[d] / counts[d] for d in sums}

print('Loading 15-min IV data and aggregating to daily means (Harney, Monroe)...')
harney_q = daily_mean_discharge('lake_harney_iv.csv')
monroe_q = daily_mean_discharge('lake_monroe_iv.csv')
harney_h = daily_mean_gage_height('lake_harney_iv.csv')
monroe_h = daily_mean_gage_height('lake_monroe_iv.csv')
print(f'Harney: {len(harney_q)} days of discharge, {min(harney_q)} to {max(harney_q)}')
print(f'Monroe: {len(monroe_q)} days of discharge, {min(monroe_q)} to {max(monroe_q)}')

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

def rmse_r2(beta, rows, feat_idx, target_idx):
    ys = [r[target_idx] for r in rows]
    ymean = sum(ys) / len(ys)
    sstot = sum((y - ymean) ** 2 for y in ys)
    ssres = 0.0
    for r in rows:
        pred = predict(beta, [r[i] for i in feat_idx])
        ssres += (r[target_idx] - pred) ** 2
    n = len(rows)
    return (ssres / n) ** 0.5, (1 - ssres / sstot if sstot > 0 else float('nan'))

all_dates = sorted(set(harney_q) & set(monroe_q))
TRAIN_END = datetime.date(2020, 12, 31)

print(f'\n=== Step 1: discharge routing, Harney(t) -> Monroe(t) ===')
print(f'{len(all_dates)} days with both Harney and Monroe discharge\n')

rows_full = []
for d in all_dates:
    i_t = harney_q.get(d)
    i_t1 = harney_q.get(d - datetime.timedelta(days=1))
    o_t1 = monroe_q.get(d - datetime.timedelta(days=1))
    o_t = monroe_q.get(d)
    if None in (i_t, i_t1, o_t1, o_t): continue
    rows_full.append((d, i_t, i_t1, o_t1, o_t))

train_rows = [r for r in rows_full if r[0] <= TRAIN_END]
test_rows = [r for r in rows_full if r[0] > TRAIN_END]
print(f'n_train={len(train_rows)}  n_test={len(test_rows)}')

# Baseline A: naive same-day linear fit, Monroe(t) ~ Harney(t)
betaA = fit_ols([[r[1]] for r in train_rows], [r[4] for r in train_rows])
rmseA, r2A = rmse_r2(betaA, test_rows, [1], 4)

# Baseline B: pure persistence, Monroe(t) ~ Monroe(t-1)
betaB = fit_ols([[r[3]] for r in train_rows], [r[4] for r in train_rows])
rmseB, r2B = rmse_r2(betaB, test_rows, [3], 4)

# Routing: Monroe(t) ~ Harney(t), Harney(t-1), Monroe(t-1)  [Muskingum-equivalent ARX]
betaC = fit_ols([[r[1], r[2], r[3]] for r in train_rows], [r[4] for r in train_rows])
rmseC, r2C = rmse_r2(betaC, test_rows, [1, 2, 3], 4)

print(f'A) naive same-day Harney(t)->Monroe(t):        RMSE={rmseA:8.1f} cfs  R2={r2A:.4f}')
print(f'B) persistence Monroe(t-1)->Monroe(t):          RMSE={rmseB:8.1f} cfs  R2={r2B:.4f}')
print(f'C) routing I(t),I(t-1),O(t-1)->O(t):            RMSE={rmseC:8.1f} cfs  R2={r2C:.4f}')
print(f'   fitted: O(t) = {betaC[0]:.2f} + {betaC[1]:.4f}*I(t) + {betaC[2]:.4f}*I(t-1) + {betaC[3]:.4f}*O(t-1)')

c0, c1, c2 = betaC[1], betaC[2], betaC[3]
csum = c0 + c1 + c2
print(f'   C0+C1+C2 = {csum:.3f} (should be close to 1.0 for a real mass-conserving routing fit)')
# Back out K (travel time, days) and X from Muskingum C0,C1,C2 formulas (dt=1 day):
# C0 = (dt - 2KX) / (2K(1-X) + dt); C1 = (dt + 2KX) / (2K(1-X) + dt); C2 = (2K(1-X) - dt) / (2K(1-X) + dt)
# => denom = 2K(1-X) + dt ; C0+C1 = 2dt/denom => denom = 2dt/(C0+C1)
dt = 1.0
if (c0 + c1) > 1e-9:
    denom = 2 * dt / (c0 + c1)
    K_times_1mX = (denom - dt) / 2.0
    KX = (c1 * denom - dt) / 2.0
    if K_times_1mX + KX > 1e-9:
        K = K_times_1mX + KX
        X = KX / K if K > 1e-9 else float('nan')
        print(f'   implied Muskingum K (travel time) = {K:.2f} days, X (weighting) = {X:.3f}')

print(f'\n=== Step 2: does routed Harney improve the Jesup same-day translation? ===')

jesup = {}
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        d = datetime.date.fromisoformat(row['date'])
        if row['jesup_water_level_ft']:
            jesup[d] = float(row['jesup_water_level_ft'])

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

harney_h_dv, monroe_h_dv = {}, {}
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        d = datetime.date.fromisoformat(row['date'])
        if row['harney_gage_height_ft']:
            harney_h_dv[d] = float(row['harney_gage_height_ft'])
monroe_h_dv = load_dv_simple('monroe_dv.rdb')

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

# Fit an equivalent routing relationship in GAGE HEIGHT terms (what jesup_translate actually
# consumes), same C-style ARX structure: Harney_h(t), Harney_h(t-1), Monroe_h(t-1) -> Monroe_h(t)
rows_h = []
for d in sorted(set(harney_h_dv) & set(monroe_h_dv)):
    h_t = harney_h_dv.get(d)
    h_t1 = harney_h_dv.get(d - datetime.timedelta(days=1))
    m_t1 = monroe_h_dv.get(d - datetime.timedelta(days=1))
    m_t = monroe_h_dv.get(d)
    if None in (h_t, h_t1, m_t1, m_t): continue
    rows_h.append((d, h_t, h_t1, m_t1, m_t))

train_h = [r for r in rows_h if r[0] <= TRAIN_END]
beta_route_h = fit_ols([[r[1], r[2], r[3]] for r in train_h], [r[4] for r in train_h])
print(f'Height-space routing fit: Monroe_h(t) = {beta_route_h[0]:.3f} + {beta_route_h[1]:.3f}*Harney_h(t)'
      f' + {beta_route_h[2]:.3f}*Harney_h(t-1) + {beta_route_h[3]:.3f}*Monroe_h(t-1)')

def routed_monroe_implied_harney(d):
    """What Harney height, used alone same-day (ignoring the t-1 terms), would have to be to
    reproduce the ROUTED model's predicted Monroe(t) - i.e. a lag-corrected 'effective' Harney
    signal, holding Monroe's own persistence term fixed at its real observed value. This isolates
    just the routing correction without changing what Monroe-side information jesup_translate
    already effectively has access to."""
    h_t = harney_h_dv.get(d)
    h_t1 = harney_h_dv.get(d - datetime.timedelta(days=1))
    if h_t is None or h_t1 is None: return None
    base = beta_route_h[0] + beta_route_h[1]*h_t + beta_route_h[2]*h_t1
    naive_contribution = beta_route_h[0] + beta_route_h[1]*h_t + beta_route_h[2]*h_t  # as if lag-free
    # Return the correction delta to add to raw Harney height's effective contribution
    return base - naive_contribution  # = beta_route_h[2] * (h_t1 - h_t)

residuals_raw, residuals_routed = [], []
for d, j in jesup.items():
    h, m = harney_h_dv.get(d), monroe_h_dv.get(d)
    if h is None or m is None: continue
    pred_raw = jesup_translate(h, m)
    correction = routed_monroe_implied_harney(d)
    h_adj = h + (correction if correction is not None else 0.0)
    pred_routed = jesup_translate(h_adj, m)
    residuals_raw.append((d, h, m, j, j - pred_raw))
    residuals_routed.append((d, h, m, j, j - pred_routed))

def summarize(label, residuals):
    errs = [r[4] for r in residuals]
    rmse = (sum(e*e for e in errs)/len(errs))**0.5
    worst = sorted(residuals, key=lambda r: -abs(r[4]))[:5]
    print(f'{label}: n={len(residuals)}  RMSE={rmse:.4f} ft')
    for d, h, m, j, resid in worst:
        print(f'    {d}  Harney={h:.2f} Monroe={m:.2f} Jesup={j:.2f}  resid={resid:+.2f}')

summarize('Raw same-day translation', residuals_raw)
print()
summarize('Lag-corrected (routed) translation', residuals_routed)
