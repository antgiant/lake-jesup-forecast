"""Direct test of the user's idea #3, refined: a genuine HARD regime split (unweighted OLS fit on
only the storm-defined subset, not magnitude-weighting everything together), with RAIN VOLUME
(not predicted H/M delta) as both the population-defining criterion AND the live trigger -
anchored to the bend thresholds found in bend_threshold_by_day.py (a real, diverse-event
phenomenon, not just Ian). Day 1 kept exactly as shipped (too few extreme samples to
characterize reliably, and already has its own separate onset detector). Days 2-8 compare:
current shipped (H/M-severity continuous blend, weighted storm fit) vs rain-volume hard-split.
"""
import backtest_personal2 as bt

STEPS_PER_DAY = 4
CUTOFF_RATE = 0.15

# Bend thresholds found empirically (bend_threshold_by_day.py), in inches of total (basin+local)
# forecast rain volume over the k-day window.
RAIN_THRESHOLD = {8: 12, 12: 12, 16: 12, 20: 15, 24: 15, 28: 15, 32: 15}
RAMP_WIDTH = 4  # in - continuous ramp from threshold-RAMP_WIDTH/2 to threshold+RAMP_WIDTH/2,
                # rather than a hard discontinuous switch (smoother, avoids a cliff at the boundary)

def rain_volume(dt, k):
    k_qpf = min(k, bt.QPF_HORIZON_STEPS)
    frb = bt.future_sum(bt.basin, dt, k_qpf)
    frl = bt.future_sum(bt.local, dt, k_qpf)
    if frb is None or frl is None: return None
    return frb + frl

def fit_hard_split(series, dates, k, wek_beta, surge_beta, threshold, simple=False):
    """Unweighted OLS on ONLY the subset where rain_volume(dt,k) >= threshold - a genuine hard
    split, not magnitude-weighting everything together. simple=True: a reduced, less-collinear
    feature set (v, trend, frb, frl, wf, sf only - drop burst_b/burst_l/late_b/late_l, the terms
    most correlated with frb/frl within a RAIN-SELECTED subpopulation) - a restricted population
    can't reliably identify the full 12-feature set (see diagnose_rainvol_blowup.py: the trend
    coefficient blows up to -4.70 at k=32 with the full set, wildly out of line with neighboring
    k's -0.26/0.39)."""
    X, Y = [], []
    for dt in dates:
        rv = rain_volume(dt, k)
        if rv is None or rv < threshold: continue
        v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
        target = series.get(dt + k * bt.STEP)
        if simple:
            k_qpf = min(k, bt.QPF_HORIZON_STEPS)
            frb, frl = bt.future_sum(bt.basin, dt, k_qpf), bt.future_sum(bt.local, dt, k_qpf)
            wf = bt.wekiva_forecast(wek_beta, dt, k)
            sf = bt.surge_forecast(surge_beta, dt, k)
            f = [frb, frl, wf, sf] if None not in (frb, frl, wf, sf) else None
        else:
            f = bt.featset(dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
    if len(X) < 10: return None
    return bt.fit_ols(X, Y, [1.0] * len(X))

def predict_simple(beta, series, dt, k, wek_beta, surge_beta):
    v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    if v is None or v1 is None or beta is None: return None
    k_qpf = min(k, bt.QPF_HORIZON_STEPS)
    frb, frl = bt.future_sum(bt.basin, dt, k_qpf), bt.future_sum(bt.local, dt, k_qpf)
    wf = bt.wekiva_forecast(wek_beta, dt, k)
    sf = bt.surge_forecast(surge_beta, dt, k)
    if None in (frb, frl, wf, sf): return None
    xs = [v, v - v1, frb, frl, wf, sf]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

import sys
SIMPLE = '--simple' in sys.argv

for day in range(2, 9):
    k = day * STEPS_PER_DAY
    threshold = RAIN_THRESHOLD[k]
    wek_beta_ord = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=False)
    wek_beta_st = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=True)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=False)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=True)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=False)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=True)
    beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_h_ord, weighted=False)
    beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_m_ord, weighted=False)
    # Current shipped (weighted) storm betas, for the baseline comparison
    beta_h_st_weighted = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_h_st, weighted=True)
    beta_m_st_weighted = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_m_st, weighted=True)
    # New hard-split storm betas, fit ONLY on rain_volume >= threshold samples
    beta_h_st_hard = fit_hard_split(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_h_st, threshold, simple=SIMPLE)
    beta_m_st_hard = fit_hard_split(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_m_st, threshold, simple=SIMPLE)
    if beta_h_st_hard is None or beta_m_st_hard is None:
        print(f'day {day}: not enough training samples above threshold={threshold}in, skipping')
        continue

    test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
    rows_current, rows_rainvol = [], []
    for dt in test_dates:
        now_date = dt.date()
        target_date = (dt + k * bt.STEP).date()
        actual_now = bt.jesup_daily.get(now_date)
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue

        h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
        m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
        if h_ord is None or m_ord is None: continue
        realized = actual_target - actual_now

        # --- current shipped: H/M-severity continuous blend, weighted storm betas ---
        h_st_w = bt.predict_ahead(beta_h_st_weighted, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
        m_st_w = bt.predict_ahead(beta_m_st_weighted, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
        if h_st_w is not None and m_st_w is not None:
            h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
            severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
            blend_c = 0.0 if severity <= bt.BLEND_LOW else (
                1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))
            h_c = blend_c * h_st_w + (1 - blend_c) * h_ord
            m_c = blend_c * m_st_w + (1 - blend_c) * m_ord
            pred_c = bt.jesup_translate(h_c, m_c) + bt.decayed_bias(bias, k)
            rows_current.append((realized, actual_target - pred_c))

        # --- rain-volume hard-split regime, rain-volume trigger ---
        predict_fn = predict_simple if SIMPLE else bt.predict_ahead
        h_st_h = predict_fn(beta_h_st_hard, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
        m_st_h = predict_fn(beta_m_st_hard, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
        if h_st_h is not None and m_st_h is not None:
            rv = rain_volume(dt, k)
            rv = rv if rv is not None else 0.0
            lo, hi = threshold - RAMP_WIDTH/2, threshold + RAMP_WIDTH/2
            blend_r = 0.0 if rv <= lo else (1.0 if rv >= hi else (rv - lo) / (hi - lo))
            h_r = blend_r * h_st_h + (1 - blend_r) * h_ord
            m_r = blend_r * m_st_h + (1 - blend_r) * m_ord
            pred_r = bt.jesup_translate(h_r, m_r) + bt.decayed_bias(bias, k)
            rows_rainvol.append((realized, actual_target - pred_r))

    cutoff = CUTOFF_RATE * day
    for label, rows in [('CURRENT (H/M severity)', rows_current), ('RAIN-VOLUME hard-split', rows_rainvol)]:
        rapid = [r for r in rows if abs(r[0]) >= cutoff]
        normal = [r for r in rows if abs(r[0]) < cutoff]
        mx = max(abs(r[1]) for r in rapid)
        mn_r = sum(abs(r[1]) for r in rapid) / len(rapid)
        mn_n = sum(abs(r[1]) for r in normal) / len(normal)
        print(f'day {day} [{label:<24}]: rapid_max={mx*12:>6.1f}in  rapid_mean={mn_r*12:>5.1f}in  normal_mean={mn_n*12:>5.2f}in')
    print()
