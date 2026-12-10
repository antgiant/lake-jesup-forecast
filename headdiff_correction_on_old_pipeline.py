"""Diagnosed WHY both previous k=9 attempts failed:
 - Free-refit of translate on forecast pairs: unstable, amplifies correlated forecast error
   through an unconstrained h*m interaction (Ian -1.50).
 - One-shot head-diff model using TODAY's head-difference as a frozen input to predict day+9:
   today's backwater regime simply isn't the regime that will exist 9 days from now once a storm
   has fully developed - it's the wrong state to freeze (Ian -1.50 again, same number,
   independently).
 - Naive recursive chaining of the validated 1-day step: compounds error geometrically with no
   data assimilation, catastrophic by day 14.

The actual pattern behind every improvement that DID work in this project (Sanford-as-feature,
staged Wekiva, surge-chain propagation) is the same: keep the existing, stable, well-behaved
pipeline as the backbone, and add ONE small, physically-motivated, narrowly-scoped correction
term fit on THOUSANDS of ordinary days (not just the ~8 named storms) - never replace the whole
thing wholesale.

Correction here: regress the OLD pipeline's own k=9 residual against (a) today's REAL head
difference (jesup(t)-monroe(t), known, no forecasting needed) and (b) how much Monroe is
forecast to rise over the next 9 days (already-computed from the existing Monroe model) - the
hypothesis being that when Jesup is already riding low relative to Monroe AND Monroe is forecast
to rise sharply, backwater will restrict Jesup's drainage more than the old linear translate
assumes. Fit on ALL ~9,500 training days via honest leave-storm-year-out, not just storms.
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

def predict(beta, xs):
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

def harney_feats(d, k):
    v, v1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    if None in (v, v1, tb, fb, tl, fl): return None
    return [v, v - v1, tb, fb, tl, fl]

def monroe_feats_routed(d, k):
    v, v1 = monroe.get(d), monroe.get(d - datetime.timedelta(days=1))
    tb, fb = trailing_sum(basin_rain, d), future_sum(basin_rain, d, k)
    tl, fl = trailing_sum(sfb, d), future_sum(sfb, d, k)
    hv, hv1 = harney.get(d), harney.get(d - datetime.timedelta(days=1))
    if None in (v, v1, tb, fb, tl, fl, hv, hv1): return None
    return [v, v - v1, tb, fb, tl, fl, hv, hv - hv1]

def fit_ahead(feat_fn, target_series, dates, k):
    X, Y = [], []
    for d in dates:
        xs = feat_fn(d, k)
        target = target_series.get(d + datetime.timedelta(days=k))
        if xs is None or target is None: continue
        X.append(xs); Y.append(target)
    if len(X) < 50: return None
    return fit_ols(X, Y)

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate_OLD(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

def old_pred(d, k, beta_h, beta_m):
    hf = harney_feats(d, k); mf = monroe_feats_routed(d, k)
    if hf is None or mf is None: return None
    return jesup_translate_OLD(predict(beta_h, hf), predict(beta_m, mf))

def correction_features(d, k, beta_h, beta_m, variant):
    j, m = jesup.get(d), monroe.get(d)
    hf = harney_feats(d, k); mf = monroe_feats_routed(d, k)
    if j is None or m is None or hf is None or mf is None: return None
    m_fore = predict(beta_m, mf)
    h_fore = predict(beta_h, hf)
    head_diff_now = j - m
    monroe_rise = m_fore - m
    harney_rise = h_fore - harney.get(d, h_fore)
    if variant == 'none':
        return []
    if variant == 'linear':
        return [head_diff_now, monroe_rise]
    if variant == 'interaction':
        below = min(0.0, head_diff_now)  # already below/near Monroe now
        return [head_diff_now, monroe_rise, below * monroe_rise]
    if variant == 'full':
        below = min(0.0, head_diff_now)
        return [head_diff_now, monroe_rise, below * monroe_rise, harney_rise]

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
train_dates_2022 = [d for d in all_dates if d.year != 2022]
test2022 = [d for d in all_dates if d.year == 2022]

for K in (5, 7, 9):
    print(f'=========== K={K} ===========')

    # baseline: old pipeline (now using ROUTED monroe, the validated standalone Monroe win)
    beta_h0 = fit_ahead(harney_feats, harney, train_dates_2022, K)
    beta_m0 = fit_ahead(monroe_feats_routed, monroe, train_dates_2022, K)
    errs0 = []
    for d in test2022:
        actual = jesup.get(d + datetime.timedelta(days=K))
        pred = old_pred(d, K, beta_h0, beta_m0)
        if actual is None or pred is None: continue
        errs0.append(actual - pred)
    rmse0 = (sum(e*e for e in errs0)/len(errs0))**0.5 if errs0 else float('nan')
    misses0 = []
    for date_str, lbl, win in events:
        pd_ = peak_dates[lbl]; issue = pd_ - datetime.timedelta(days=K)
        train = [d for d in all_dates if d.year != pd_.year]
        bh = fit_ahead(harney_feats, harney, train, K); bm = fit_ahead(monroe_feats_routed, monroe, train, K)
        if bh is None or bm is None: continue
        pred = old_pred(issue, K, bh, bm)
        if pred is None: continue
        misses0.append((lbl, jesup[pd_] - pred))
    mean0 = sum(abs(m) for _, m in misses0)/len(misses0) if misses0 else float('nan')
    print(f'  baseline (old translate + routed Monroe)   RMSE={rmse0:.3f}  mean|miss|={mean0:.3f}')
    print('      [' + '  '.join(f'{l}={m:+.2f}' for l, m in misses0) + ']')

    for variant in ('linear', 'interaction', 'full'):
        # fit correction on TRAIN-only residuals (honest: correction beta fit on train, not test)
        bh = fit_ahead(harney_feats, harney, train_dates_2022, K)
        bm = fit_ahead(monroe_feats_routed, monroe, train_dates_2022, K)
        Xc, Yc = [], []
        for d in train_dates_2022:
            feats = correction_features(d, K, bh, bm, variant)
            pred = old_pred(d, K, bh, bm)
            actual = jesup.get(d + datetime.timedelta(days=K))
            if feats is None or pred is None or actual is None: continue
            Xc.append(feats); Yc.append(actual - pred)
        beta_c = fit_ols(Xc, Yc) if Xc else None
        if beta_c is None:
            print(f'  correction={variant}: insufficient data'); continue

        errs = []
        for d in test2022:
            actual = jesup.get(d + datetime.timedelta(days=K))
            base = old_pred(d, K, bh, bm)
            feats = correction_features(d, K, bh, bm, variant)
            if actual is None or base is None or feats is None: continue
            corr = predict(beta_c, feats)
            errs.append(actual - (base + corr))
        rmse = (sum(e*e for e in errs)/len(errs))**0.5 if errs else float('nan')

        misses = []
        for date_str, lbl, win in events:
            pd_ = peak_dates[lbl]; issue = pd_ - datetime.timedelta(days=K)
            train = [d for d in all_dates if d.year != pd_.year]
            bh_e = fit_ahead(harney_feats, harney, train, K); bm_e = fit_ahead(monroe_feats_routed, monroe, train, K)
            if bh_e is None or bm_e is None: continue
            Xc2, Yc2 = [], []
            for d in train:
                feats = correction_features(d, K, bh_e, bm_e, variant)
                pred = old_pred(d, K, bh_e, bm_e)
                actual = jesup.get(d + datetime.timedelta(days=K))
                if feats is None or pred is None or actual is None: continue
                Xc2.append(feats); Yc2.append(actual - pred)
            beta_c2 = fit_ols(Xc2, Yc2) if Xc2 else None
            base = old_pred(issue, K, bh_e, bm_e)
            feats_i = correction_features(issue, K, bh_e, bm_e, variant)
            if base is None or feats_i is None or beta_c2 is None: continue
            pred_final = base + predict(beta_c2, feats_i)
            misses.append((lbl, jesup[pd_] - pred_final))
        mean_abs = sum(abs(m) for _, m in misses)/len(misses) if misses else float('nan')
        print(f'  correction={variant:<12}                      RMSE={rmse:.3f}  mean|miss|={mean_abs:.3f}')
        print('      [' + '  '.join(f'{l}={m:+.2f}' for l, m in misses) + ']')
    print()
