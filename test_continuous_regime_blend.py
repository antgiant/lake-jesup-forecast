"""Next idea flagged in the Fay diagnosis: a CONTINUOUS blend between weighted/unweighted
predictions (scaled by how far the triggering signal sits above its own threshold) instead of
the current binary on/off regime switch. Fay's trend_h (0.295) is only modestly above its 0.17
threshold; Milton's presumably triggers much harder. Blend the OUTPUT (not the coefficients) -
always compute both, mix by a continuous weight - so a storm that barely crosses the line leans
toward unweighted while one that blows past it leans toward weighted.
"""
import datetime
import backtest_personal2 as bt

K = bt.K

def excess_ratio(dt):
    """How far the single worst-exceeded signal sits above its own threshold, as a ratio
    (0 = at or below every threshold, 1 = exactly 2x the threshold that fired)."""
    v_h, v1_h = bt.harney.get(dt), bt.harney.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    v_m, v1_m = bt.monroe.get(dt), bt.monroe.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    trend_h = (v_h - v1_h) if None not in (v_h, v1_h) else None
    trend_m = (v_m - v1_m) if None not in (v_m, v1_m) else None
    trail_b = bt.trailing_sum(bt.basin, dt)
    trail_l = bt.trailing_sum(bt.local, dt)
    surge = bt.mayport_surge.get(dt)
    T = bt.STORM_THRESHOLDS
    ratios = []
    for val, key in [(trend_h, 'trend_h'), (trend_m, 'trend_m'), (trail_b, 'trail_basin'),
                      (trail_l, 'trail_local'), (surge, 'surge')]:
        if val is not None and T[key] > 0:
            ratios.append(val / T[key])
    return max(ratios) if ratios else 0.0

def blend_weight(dt, scale):
    r = excess_ratio(dt)
    if r <= 1.0:
        return 0.0
    return min(1.0, (r - 1.0) / scale)

def blended_predict(issue_dt, train_dates, excl_windows, scale):
    r = excess_ratio(issue_dt)
    blend = blend_weight(issue_dt, scale)
    results = {}
    for weighted in (False, True):
        wek_beta = bt.wekiva_stage1_beta(K, excl_windows, weighted=weighted)
        surge_beta_h = bt.surge_stage1_beta(bt.harney, K, excl_windows, weighted=weighted)
        surge_beta_m = bt.surge_stage1_beta(bt.monroe, K, excl_windows, weighted=weighted)
        beta_h = bt.fit_ahead(bt.harney, train_dates, K, wek_beta, surge_beta_h, weighted=weighted)
        beta_m = bt.fit_ahead(bt.monroe, train_dates, K, wek_beta, surge_beta_m, weighted=weighted)
        h = bt.predict_ahead(beta_h, bt.harney, issue_dt, K, wek_beta, surge_beta_h)
        m = bt.predict_ahead(beta_m, bt.monroe, issue_dt, K, wek_beta, surge_beta_m)
        results[weighted] = (h, m)
    h_ord, m_ord = results[False]
    h_st, m_st = results[True]
    if None in (h_ord, m_ord, h_st, m_st):
        return None, None, r, blend
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return h, m, r, blend

for scale in (1.0, 2.0, 4.0):
    print(f'=== continuous blend, scale={scale} ===')
    misses = []
    for date_str, label, win in bt.events:
        peak_date = bt.peak_dates[label]
        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * bt.STEP
        excl = [bt.exclude_window_for(peak_date)]
        train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]
        h, m, r, blend = blended_predict(issue_dt, train_dates, excl, scale)
        if h is None:
            print(f'  {label}: missing'); continue
        pred = bt.jesup_translate(h, m)
        actual = bt.jesup_daily[peak_date]
        misses.append((label, actual - pred))
        print(f'  {label:<10} excess_ratio={r:.2f} blend={blend:.2f} actual={actual:.2f} pred={pred:.2f} miss={actual-pred:+.2f}')
    if misses:
        print(f'  mean|miss| = {sum(abs(m) for _, m in misses)/len(misses):.3f}')
    print()
