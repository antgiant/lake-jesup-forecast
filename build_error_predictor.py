"""Can we predict the MAGNITUDE (and ideally direction) of Personal 2.0's own forecast error, from
information available at issue time, as an early-warning flag - rather than a binary in/out-of-
envelope check? User's direct request after the 2026 retrospective showed both NWS and Personal
2.0 badly undershooting: a rain-volume envelope flag wouldn't have caught it (verified last turn -
never fired at Nov 16/19/22 despite 4ft+ misses), because the problem wasn't forecast rain, it was
sustained antecedent wetness pushing the level into a regime (133 of ~27,593 historical samples
above Harney 11ft) this model has almost no training data for.

Approach: a SECOND regression - not improving the primary forecast, but predicting the primary
model's own SIGNED residual (actual - predicted) at issue time, from antecedent-condition features
only (never anything from the forecast window itself, which would leak the answer). If this
residual-predictor's own output correlates with the real residual on genuinely held-out data
(2022, and critically the 2026 event itself - never seen during fitting), it's a real, usable
warning signal: large |predicted residual| => low-confidence forecast, and its SIGN => likely
undershoot vs overshoot.

Uses the SAME production baked coefficients + regime-hybrid blend + bias-decay as every other
retrospective this session (backtest_personal2.py's own machinery, verified bit-for-bit identical
to production earlier this session) - the residual being predicted is the REAL deployed model's
own error, not a refit's.
"""
import datetime
import backtest_personal2 as bt
import data_store as ds
from baked_personal2_coefficients import (
    WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM,
    WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY,
)

DAY1_STEPS = 4
BLEND_LOW, BLEND_HIGH = 0.1, 0.5
BIAS_HALF_LIFE_DAYS = 8.0
K_LIST = (16, 32)  # 4 days, 8 days - the two horizons most discussed this session

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def p2_predict_at(issue_dt, k):
    storm = bt.is_storm_regime(issue_dt)
    bias = bt.live_bias(issue_dt)
    if bias is None:
        return None
    h_ord = bt.predict_ahead(HARNEY_BETA_ORDINARY[k], bt.harney, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_H_ORDINARY[k])
    h_st = bt.predict_ahead(HARNEY_BETA_STORM[k], bt.harney, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_H_STORM[k])
    m_ord = bt.predict_ahead(MONROE_BETA_ORDINARY[k], bt.monroe, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_M_ORDINARY[k])
    m_st = bt.predict_ahead(MONROE_BETA_STORM[k], bt.monroe, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_M_STORM[k])
    if None in (h_ord, h_st, m_ord, m_st):
        return None
    if k <= DAY1_STEPS:
        blend = 1.0 if storm else 0.0
    else:
        h_now, m_now = bt.harney.get(issue_dt), bt.monroe.get(issue_dt)
        severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
        blend = 0.0 if severity <= BLEND_LOW else (
            1.0 if severity >= BLEND_HIGH else (severity - BLEND_LOW) / (BLEND_HIGH - BLEND_LOW))
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return bt.jesup_translate(h, m) + decayed_bias(bias, k)

pdsi = ds.pdsi_fl03()
def pdsi_at(dt):
    """Prior-month PDSI, same 'last month genuinely before this one, not contaminated by current
    rain' convention this project already uses (see AGENTS.md's Ian/PDSI investigation)."""
    y, m = dt.year, dt.month
    m -= 1
    if m == 0:
        m, y = 12, y - 1
    return pdsi.get((y, m))

def features(dt, k):
    tr14 = bt.trailing_sum(bt.basin, dt, steps=56) or 0.0
    tr30 = bt.trailing_sum(bt.basin, dt, steps=120) or 0.0
    tr14l = bt.trailing_sum(bt.local, dt, steps=56) or 0.0
    tr30l = bt.trailing_sum(bt.local, dt, steps=120) or 0.0
    h_now, h_prev = bt.harney.get(dt), bt.harney.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    m_now, m_prev = bt.monroe.get(dt), bt.monroe.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    p = pdsi_at(dt)
    if None in (h_now, h_prev, m_now, m_prev, p):
        return None
    trend_h, trend_m = h_now - h_prev, m_now - m_prev
    return [tr14 + tr14l, tr30 + tr30l, h_now, m_now, trend_h, trend_m, float(k), p]

FEATURE_NAMES = ['trail_rain14', 'trail_rain30', 'harney_now', 'monroe_now', 'trend_h', 'trend_m', 'k', 'pdsi']

print('Building historical (issue_date, k, feature, signed_residual) samples - this walks the '
      'full record, every 3rd calendar day, at 2 lead times...')
all_dates_sorted = sorted(bt.harney)
first_date, last_date = all_dates_sorted[0].date(), all_dates_sorted[-1].date()
samples = []  # (issue_dt, k, X, y)
d = first_date
STEP_DAYS = 3
TARGET_HOUR = datetime.time(12)
while d <= last_date:
    target = datetime.datetime.combine(d, TARGET_HOUR)
    issue_dt = min(bt.harney, key=lambda x: abs((x - target).total_seconds()))
    if abs((issue_dt - target).total_seconds()) <= 6 * 3600:
        for k in K_LIST:
            pred = p2_predict_at(issue_dt, k)
            if pred is None:
                continue
            target_date = (issue_dt + k * bt.STEP).date()
            actual = bt.jesup_daily.get(target_date)
            if actual is None:
                continue
            f = features(issue_dt, k)
            if f is None:
                continue
            samples.append((issue_dt, k, f, actual - pred))
    d += datetime.timedelta(days=STEP_DAYS)

print(f'{len(samples)} usable samples across {len(set(s[0].year for s in samples))} years')

train = [(f, y) for dt, k, f, y in samples if dt.year not in (2022, 2026)]
test_2022 = [(f, y) for dt, k, f, y in samples if dt.year == 2022]
test_2026 = [(f, y, k) for dt, k, f, y in samples if dt.year == 2026]
print(f'train n={len(train)}  test_2022 n={len(test_2022)}  test_2026 n={len(test_2026)}')

X_train = [f for f, y in train]
Y_train = [y for f, y in train]
W_train = [bt.magnitude_weight(y) for f, y in train]
beta = bt.fit_ols(X_train, Y_train, W_train)
print('\nFitted residual-predictor coefficients:')
print(f'  intercept: {beta[0]:+.4f}')
for name, b in zip(FEATURE_NAMES, beta[1:]):
    print(f'  {name:<14}{b:+.5f}')

def predict_resid(beta, f):
    return beta[0] + sum(b * x for b, x in zip(beta[1:], f))

def evaluate(label, rows):
    preds = [predict_resid(beta, f) for f, y in rows]
    actuals = [y for f, y in rows]
    n = len(rows)
    mean_p, mean_a = sum(preds) / n, sum(actuals) / n
    cov = sum((p - mean_p) * (a - mean_a) for p, a in zip(preds, actuals)) / n
    sp = (sum((p - mean_p) ** 2 for p in preds) / n) ** 0.5
    sa = (sum((a - mean_a) ** 2 for a in actuals) / n) ** 0.5
    corr = cov / (sp * sa) if sp > 0 and sa > 0 else 0.0
    sign_hits = sum(1 for p, a in zip(preds, actuals) if (p > 0) == (a > 0))
    mae_naive = sum(abs(a) for a in actuals) / n
    mae_model = sum(abs(a - p) for a, p in zip(actuals, preds)) / n
    print(f'{label}: n={n}  corr(pred,actual)={corr:+.3f}  sign-match={sign_hits}/{n} ({100*sign_hits/n:.0f}%)  '
          f'MAE naive(0)={mae_naive*12:.2f}in  MAE w/ predictor={mae_model*12:.2f}in')

print('\n--- validation ---')
evaluate('TRAIN (in-sample)', train)
evaluate('TEST 2022 (held out)', test_2022)
evaluate('TEST 2026 (held out, the real target)', [(f, y) for f, y, k in test_2026])

print('\n--- binned diagnostic: does |residual| grow monotonically with harney_now or trailing '
      'rain, even if the linear regression above is too weak to capture it? bin edges computed '
      'from TRAIN only, applied to all three sets ---')
def quantile_edges(vals, n_bins):
    vs = sorted(vals)
    return [vs[int(len(vs) * i / n_bins)] for i in range(1, n_bins)]

def bin_index(v, edges):
    for i, e in enumerate(edges):
        if v <= e:
            return i
    return len(edges)

for feat_idx, feat_name in ((2, 'harney_now'), (1, 'trail_rain30')):
    train_vals = [f[feat_idx] for f, y in train]
    edges = quantile_edges(train_vals, 4)
    print(f'\n{feat_name} quartile edges (from TRAIN): {[round(e,2) for e in edges]}')
    for label, rows in (('TRAIN', train), ('TEST 2022', test_2022),
                        ('TEST 2026', [(f, y) for f, y, k in test_2026])):
        bins = {}
        for f, y in rows:
            b = bin_index(f[feat_idx], edges)
            bins.setdefault(b, []).append(y)
        line = f'  {label:<12}'
        for b in range(4):
            ys = bins.get(b, [])
            if ys:
                mean_abs = sum(abs(v) for v in ys) / len(ys)
                line += f'  Q{b+1}: {mean_abs*12:5.2f}in(n={len(ys):>4})'
            else:
                line += f'  Q{b+1}: n/a'
        print(line)

print('\n--- 2026 event specifically, by issue date ---')
print(f'{"date":<12}{"k":>4}{"actual resid(in)":>18}{"predicted resid(in)":>20}{"sign match":>12}')
for dt, k, f, y in sorted((s for s in samples if s[0].year == 2026), key=lambda s: (s[0], s[1])):
    pred_resid = predict_resid(beta, f)
    match = 'yes' if (pred_resid > 0) == (y > 0) else 'no'
    print(f'{dt.strftime("%Y-%m-%d"):<12}{k:>4}{y*12:>18.1f}{pred_resid*12:>20.1f}{match:>12}')
