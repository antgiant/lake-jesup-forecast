"""User's hypothesis: is there an obvious bend in prediction accuracy as rainfall volume
increases, at a more MODERATE threshold than the current storm-regime trigger uses? If so, that
would give a hard regime split (idea #3) real statistical power - not just Ian alone, but a whole
population of moderate-to-large rain events where the ordinary model's error measurably changes
character.

Method: compute the ORDINARY-ONLY prediction (ignore regime blending/storm coefficients entirely)
at day 1 (k=4) across ALL available years (not just the 2022 holdout - more data for a clean
curve), bin by total forecast rain volume over the k-window, and look at how error behaves per
bucket. A smooth, continuous degradation would argue against a hard split; a sudden jump/bend at
a specific, moderate (not just Ian-extreme) rain level would argue for one.
"""
import backtest_personal2 as bt

import sys as _sys
K = int(_sys.argv[2]) if len(_sys.argv) > 2 else 4
wek_beta_ord = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=False)
surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=False)
surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=False)
beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_h_ord, weighted=False)
beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_m_ord, weighted=False)

import sys
RAIN_FEATURE = sys.argv[1] if len(sys.argv) > 1 else 'future_sum'

rows = []
for dt in bt.all_dates:
    k_qpf = min(K, bt.QPF_HORIZON_STEPS)
    if RAIN_FEATURE == 'future_sum':
        frb = bt.future_sum(bt.basin, dt, k_qpf)
        frl = bt.future_sum(bt.local, dt, k_qpf)
    elif RAIN_FEATURE == 'late_window':
        frb = bt.late_window_rain(bt.basin, dt, K)
        frl = bt.late_window_rain(bt.local, dt, K)
    elif RAIN_FEATURE == 'trailing_plus_future':
        frb = (bt.trailing_sum(bt.basin, dt) or 0) + (bt.future_sum(bt.basin, dt, k_qpf) or 0)
        frl = (bt.trailing_sum(bt.local, dt) or 0) + (bt.future_sum(bt.local, dt, k_qpf) or 0)
    elif RAIN_FEATURE == 'burst':
        frb = bt.future_max24h(bt.basin, dt, k_qpf)
        frl = bt.future_max24h(bt.local, dt, k_qpf)
    if frb is None or frl is None: continue
    rain_vol = frb + frl

    target_date = (dt + K * bt.STEP).date()
    actual_now = bt.jesup_daily.get(dt.date())
    actual_target = bt.jesup_daily.get(target_date)
    bias = bt.live_bias(dt)
    if actual_now is None or actual_target is None or bias is None: continue

    h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
    m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
    if h_ord is None or m_ord is None: continue
    pred = bt.jesup_translate(h_ord, m_ord) + bt.decayed_bias(bias, K)
    err = actual_target - pred
    rows.append((rain_vol, err, dt))

print(f'{len(rows)} total samples (ordinary-only prediction, all years)\n')

# Bin by rain volume - fixed-width buckets first for a coarse look, then finer near the interesting range.
BUCKETS = [0, 0.5, 1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 15, 20, 30]
for lo, hi in zip(BUCKETS, BUCKETS[1:] + [float('inf')]):
    bucket = [r for r in rows if lo <= r[0] < hi]
    if not bucket:
        continue
    errs = [abs(e) for _, e, _ in bucket]
    mean_e = sum(errs) / len(errs)
    max_e = max(errs)
    worst_dt = max(bucket, key=lambda r: abs(r[1]))[2]
    label = f'{lo}-{hi}in' if hi != float('inf') else f'{lo}in+'
    print(f'  rain {label:>10}: n={len(bucket):>5}  mean|err|={mean_e*12:>6.2f}in  max|err|={max_e*12:>6.1f}in  (worst: {worst_dt})')
