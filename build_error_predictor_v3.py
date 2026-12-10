"""Extends build_error_predictor_v2.py's severity calibration (`|error|(in) ~ a + b*severity +
c*k`) across the FULL lead-time range the chart actually needs (k=1..32, not just 16/32) - that
version was only ever fit/validated at 4-day/8-day lead, so plugging it into the chart's per-k band
at SHORT lead (e.g. k=1, 6 hours out) was pure extrapolation and gave worse numbers than the
existing static curve (checked directly: predicted 0.282ft at k=4 vs the static curve's own 0.130ft
- backwards from what's wanted). This refit also specifically checks the LOW-severity, SHORT-k
cell, since that's exactly where the live chart's bands looked suspiciously wide (confirmed: the
existing per_horizon_rmse_personal2.json curve is a single global average across ALL historical
conditions including storm days, so it can't narrow during a confirmed-calm/ordinary regime - the
whole point of adding severity as a second input)."""
import datetime, json
import backtest_personal2 as bt
from baked_personal2_coefficients import (
    WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM,
    WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY,
)

DAY1_STEPS = 4
BLEND_LOW, BLEND_HIGH = 0.1, 0.5
BIAS_HALF_LIFE_DAYS = 8.0
K_LIST = (1, 2, 4, 6, 8, 12, 16, 20, 24, 28, 32)

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def predict_and_severity(issue_dt, k):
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

print('Sweeping full historical record (every 3rd day, k in', K_LIST, ') for severity + actual error...')
all_dates_sorted = sorted(bt.harney)
first_date, last_date = all_dates_sorted[0].date(), all_dates_sorted[-1].date()
samples = []  # (issue_dt, k, severity, abs_error_ft)
d = first_date
STEP_DAYS = 3
TARGET_HOUR = datetime.time(12)
while d <= last_date:
    target = datetime.datetime.combine(d, TARGET_HOUR)
    issue_dt = min(bt.harney, key=lambda x: abs((x - target).total_seconds()))
    if abs((issue_dt - target).total_seconds()) <= 6 * 3600:
        for k in K_LIST:
            pred, severity = predict_and_severity(issue_dt, k)
            if pred is None:
                continue
            target_date = (issue_dt + k * bt.STEP).date()
            actual = bt.jesup_daily.get(target_date)
            if actual is None:
                continue
            samples.append((issue_dt, k, severity, abs(actual - pred)))
    d += datetime.timedelta(days=STEP_DAYS)

print(f'{len(samples)} usable samples')

train = [s for s in samples if s[0].year not in (2022, 2026)]
test_2022 = [s for s in samples if s[0].year == 2022]
test_2026 = [s for s in samples if s[0].year == 2026]
print(f'train n={len(train)}  test_2022 n={len(test_2022)}  test_2026 n={len(test_2026)}')

print('\n--- Calibration: fit |error|(in) ~ a + b*severity + c*k on TRAIN (full k range) ---')
X_cal = [[s[2], float(s[1])] for s in train]
Y_cal = [s[3] * 12 for s in train]
W_cal = [1.0] * len(train)
cal_beta = bt.fit_ols(X_cal, Y_cal, W_cal)
print(f'  |error|(in) = {cal_beta[0]:.3f} + {cal_beta[1]:.3f}*severity + {cal_beta[2]:.4f}*k')

def predicted_error_in(severity, k):
    return max(0.1, cal_beta[0] + cal_beta[1] * severity + cal_beta[2] * k)

for label, rows in (('TRAIN', train), ('TEST 2022', test_2022), ('TEST 2026', test_2026)):
    preds = [predicted_error_in(s[2], s[1]) for s in rows]
    actuals = [s[3] * 12 for s in rows]
    mae = sum(abs(p - a) for p, a in zip(preds, actuals)) / len(rows)
    mean_actual = sum(actuals) / len(rows)
    print(f'{label:<12} mean|actual|={mean_actual:.2f}in  calibration MAE={mae:.2f}in')

print('\n--- Compare against existing static per_horizon_rmse_personal2.json, by k, split by severity ---')
static_curve = {int(k): v for k, v in json.load(open('per_horizon_rmse_personal2.json')).items()}
print(f'{"k":>4}{"days":>7}{"static(in)":>12}{"calib@sev=0(in)":>18}{"calib@sev=0.3(in)":>20}{"calib@sev=0.6(in)":>20}{"n":>6}{"mean|actual|(in)":>18}')
for k in K_LIST:
    rows_k = [s for s in train + test_2022 + test_2026 if s[1] == k]
    static_in = static_curve.get(k, float('nan')) * 12
    mean_actual = sum(s[3] * 12 for s in rows_k) / len(rows_k) if rows_k else float('nan')
    print(f'{k:>4}{k/4:>7.2f}{static_in:>12.2f}{predicted_error_in(0.0, k):>18.2f}'
          f'{predicted_error_in(0.3, k):>20.2f}{predicted_error_in(0.6, k):>20.2f}{len(rows_k):>6}{mean_actual:>18.2f}')

print('\n--- Severity distribution (how often is severity actually this high, by k) ---')
for k in K_LIST:
    rows_k = [s for s in train + test_2022 + test_2026 if s[1] == k]
    sevs = sorted(s[2] for s in rows_k)
    n = len(sevs)
    if n:
        print(f'k={k:<4} n={n:<6} median_severity={sevs[n//2]:.3f}  p90_severity={sevs[int(n*0.9)]:.3f}  max_severity={sevs[-1]:.3f}')
