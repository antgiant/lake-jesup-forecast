"""Two structurally different candidates for flagging likely forecast error, after both the
signed-residual regression and the trail_rain30 magnitude threshold failed to generalize (see
AGENTS.md): both reuse information ALREADY computed or cheaply derivable, rather than another
single-feature threshold.

1. Within-model regime disagreement ("severity"): Personal 2.0 already computes an "ordinary" and
   a "storm" prediction every cycle and blends them by `severity = max(|Δharney_ord|, |Δmonroe_ord|)`
   - free, already in the pipeline. Large severity means the regime call matters a lot right now.
   Does severity ITSELF (not just as a blend weight) correlate with eventual |error|?

2. Mahalanobis distance: is today's full combination of conditions (level, trend, rain, recent
   rate) unusual relative to the historical cloud, even if no single feature crosses its own
   threshold? Catches Nicole's case in principle (unusual COMBINATION, not an extreme single
   value) in a way a univariate rain check structurally cannot.

Both validated the same way as every prior check this session: full historical sweep (excluding
2022/2026), tested out-of-sample on 2022 AND 2026, AND checked against all 5 named storms
individually (not just 2026 alone) - the exact thing that sank trail_rain30 last round.
"""
import datetime
import backtest_personal2 as bt
from baked_personal2_coefficients import (
    WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM,
    WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY,
)

DAY1_STEPS = 4
BLEND_LOW, BLEND_HIGH = 0.1, 0.5
BIAS_HALF_LIFE_DAYS = 8.0
K_LIST = (16, 32)

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def predict_and_severity(issue_dt, k):
    """Returns (final_prediction, severity) or (None, None)."""
    storm = bt.is_storm_regime(issue_dt)
    bias = bt.live_bias(issue_dt)
    if bias is None:
        return None, None
    h_ord = bt.predict_ahead(HARNEY_BETA_ORDINARY[k], bt.harney, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_H_ORDINARY[k])
    h_st = bt.predict_ahead(HARNEY_BETA_STORM[k], bt.harney, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_H_STORM[k])
    m_ord = bt.predict_ahead(MONROE_BETA_ORDINARY[k], bt.monroe, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_M_ORDINARY[k])
    m_st = bt.predict_ahead(MONROE_BETA_STORM[k], bt.monroe, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_M_STORM[k])
    if None in (h_ord, h_st, m_ord, m_st):
        return None, None
    h_now, m_now = bt.harney.get(issue_dt), bt.monroe.get(issue_dt)
    severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
    if k <= DAY1_STEPS:
        blend = 1.0 if storm else 0.0
    else:
        blend = 0.0 if severity <= BLEND_LOW else (
            1.0 if severity >= BLEND_HIGH else (severity - BLEND_LOW) / (BLEND_HIGH - BLEND_LOW))
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    pred = bt.jesup_translate(h, m) + decayed_bias(bias, k)
    return pred, severity

def mv_features(dt):
    """Compact multivariate feature vector for Mahalanobis distance - level, trend, trailing rain
    (14d/30d), same spirit as build_error_predictor.py's feature set minus k/pdsi (distance should
    be computed in CONDITION space, not mixed with the lead-time/calendar terms)."""
    h_now, h_prev = bt.harney.get(dt), bt.harney.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    m_now, m_prev = bt.monroe.get(dt), bt.monroe.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    tr14 = (bt.trailing_sum(bt.basin, dt, steps=56) or 0.0) + (bt.trailing_sum(bt.local, dt, steps=56) or 0.0)
    tr30 = (bt.trailing_sum(bt.basin, dt, steps=120) or 0.0) + (bt.trailing_sum(bt.local, dt, steps=120) or 0.0)
    if None in (h_now, h_prev, m_now, m_prev):
        return None
    return [h_now, m_now, h_now - h_prev, m_now - m_prev, tr14, tr30]

print('Sweeping full historical record (every 3rd day, k in 16/32) for severity + Mahalanobis '
      'features + actual error...')
all_dates_sorted = sorted(bt.harney)
first_date, last_date = all_dates_sorted[0].date(), all_dates_sorted[-1].date()
samples = []  # (issue_dt, k, severity, mv_feat, abs_error_ft)
d = first_date
STEP_DAYS = 3
TARGET_HOUR = datetime.time(12)
while d <= last_date:
    target = datetime.datetime.combine(d, TARGET_HOUR)
    issue_dt = min(bt.harney, key=lambda x: abs((x - target).total_seconds()))
    if abs((issue_dt - target).total_seconds()) <= 6 * 3600:
        mvf = mv_features(issue_dt)
        for k in K_LIST:
            pred, severity = predict_and_severity(issue_dt, k)
            if pred is None or mvf is None:
                continue
            target_date = (issue_dt + k * bt.STEP).date()
            actual = bt.jesup_daily.get(target_date)
            if actual is None:
                continue
            samples.append((issue_dt, k, severity, mvf, abs(actual - pred)))
    d += datetime.timedelta(days=STEP_DAYS)

print(f'{len(samples)} usable samples')

train = [s for s in samples if s[0].year not in (2022, 2026)]
test_2022 = [s for s in samples if s[0].year == 2022]
test_2026 = [s for s in samples if s[0].year == 2026]
print(f'train n={len(train)}  test_2022 n={len(test_2022)}  test_2026 n={len(test_2026)}')

# --- Mahalanobis distance setup (TRAIN only) ---
n_feat = len(train[0][3])
mv_train = [s[3] for s in train]
means = [sum(v[i] for v in mv_train) / len(mv_train) for i in range(n_feat)]
cov = [[0.0] * n_feat for _ in range(n_feat)]
for v in mv_train:
    dv = [v[i] - means[i] for i in range(n_feat)]
    for i in range(n_feat):
        for j in range(n_feat):
            cov[i][j] += dv[i] * dv[j]
for i in range(n_feat):
    for j in range(n_feat):
        cov[i][j] /= len(mv_train)
# ridge for numerical stability (tiny features like trend can be near-collinear)
for i in range(n_feat):
    cov[i][i] += 1e-6

def mahalanobis_sq(v):
    dv = [v[i] - means[i] for i in range(n_feat)]
    w = bt.solve_linear([row[:] for row in cov], dv)
    return sum(wi * dvi for wi, dvi in zip(w, dv))

def corr(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    return sxy / (sxx * syy) ** 0.5 if sxx > 0 and syy > 0 else 0.0

print('\n--- Severity vs |error| ---')
for label, rows in (('TRAIN', train), ('TEST 2022', test_2022), ('TEST 2026', test_2026)):
    sev = [s[2] for s in rows]
    err = [s[4] * 12 for s in rows]
    print(f'{label:<12} n={len(rows):<6} corr(severity, |error|) = {corr(sev, err):+.3f}')

print('\n--- Mahalanobis distance vs |error| ---')
for s in train + test_2022 + test_2026:
    pass  # placeholder, mdist computed below per-set to keep memory light
for label, rows in (('TRAIN', train), ('TEST 2022', test_2022), ('TEST 2026', test_2026)):
    md = [mahalanobis_sq(s[3]) ** 0.5 for s in rows]
    err = [s[4] * 12 for s in rows]
    print(f'{label:<12} n={len(rows):<6} corr(mahalanobis, |error|) = {corr(md, err):+.3f}')

print('\n--- Named-storm cross-check (K=32, issue times 10/7/5/3 days before each peak) ---')
print(f'{"storm":<10}{"issue date":<12}{"severity":>10}{"mahalanobis":>13}{"|error|(in)":>12}')
for date_str, label, win in bt.events:
    peak_date = bt.peak_dates[label]
    for days_before in (10, 7, 5, 3):
        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - datetime.timedelta(days=days_before)
        issue_dt = min(bt.harney, key=lambda x: abs((x - issue_dt).total_seconds()))
        pred, severity = predict_and_severity(issue_dt, 32)
        mvf = mv_features(issue_dt)
        if pred is None or mvf is None:
            continue
        target_date = (issue_dt + 32 * bt.STEP).date()
        actual = bt.jesup_daily.get(target_date)
        if actual is None:
            continue
        md = mahalanobis_sq(mvf) ** 0.5
        err_in = abs(actual - pred) * 12
        print(f'{label:<10}{issue_dt.strftime("%Y-%m-%d"):<12}{severity:>10.3f}{md:>13.2f}{err_in:>12.1f}')

print('\n--- Calibration: fit |error|(in) ~ a + b*severity + c*k on TRAIN, check calibration '
      'out of sample (not just correlation - does the predicted inches actually land close?) ---')
X_cal = [[s[2], float(s[1])] for s in train]
Y_cal = [s[4] * 12 for s in train]
W_cal = [1.0] * len(train)  # unweighted - the TARGET here already IS |error|, no attenuation risk
cal_beta = bt.fit_ols(X_cal, Y_cal, W_cal)
print(f'  |error|(in) = {cal_beta[0]:.3f} + {cal_beta[1]:.3f}*severity + {cal_beta[2]:.4f}*k')

def predicted_error_in(severity, k):
    return cal_beta[0] + cal_beta[1] * severity + cal_beta[2] * k

for label, rows in (('TRAIN', train), ('TEST 2022', test_2022), ('TEST 2026', test_2026)):
    preds = [predicted_error_in(s[2], s[1]) for s in rows]
    actuals = [s[4] * 12 for s in rows]
    mae = sum(abs(p - a) for p, a in zip(preds, actuals)) / len(rows)
    mean_actual = sum(actuals) / len(rows)
    # quartile check: does the TOP predicted-error quartile actually contain bigger real errors?
    paired = sorted(zip(preds, actuals))
    q = len(paired) // 4
    low_q_actual = sum(a for p, a in paired[:q]) / q
    high_q_actual = sum(a for p, a in paired[-q:]) / q
    print(f'{label:<12} mean|actual|={mean_actual:.2f}in  calibration MAE={mae:.2f}in  '
          f'lowest-predicted-quartile actual avg={low_q_actual:.2f}in  highest-predicted-quartile actual avg={high_q_actual:.2f}in')

print('\n--- 2026 event, by issue date (k=32) ---')
print(f'{"date":<12}{"severity":>10}{"mahalanobis":>13}{"|error|(in)":>12}')
for dt, k, severity, mvf, err in sorted((s for s in samples if s[0].year == 2026 and s[1] == 32), key=lambda s: s[0]):
    md = mahalanobis_sq(mvf) ** 0.5
    print(f'{dt.strftime("%Y-%m-%d"):<12}{severity:>10.3f}{md:>13.2f}{err*12:>12.1f}')
