"""Re-test of the Ian-onset hinge-rain idea (test_quad_rain_1day.py), which found "only marginal
help" (20.7 -> 19.9 in) and was shelved as a genuine extrapolation limit. That test predates the
live bias-anchor fix entirely (jesup_translate(h,m) with no live_bias()/decayed_bias() applied -
confirmed by reading the original script) - it was run against a harness whose own day-1 normal-
mean error (1.07in) was itself ~4x the stated target before that fix, and whose rapid-max number
at day 1 (16.9in, per AGENTS.md) comes from a DIFFERENT, bias-anchored run than the one that
evaluated the hinge terms. Retest under the CURRENT architecture (bias anchor + decay, current
BLEND_LOW/HIGH, current late-window-rain feature already in featset) to see whether the hinge
terms' apparent marginal benefit holds, strengthens, or vanishes once evaluated on a correctly
anchored baseline.
"""
import backtest_personal2 as bt

K = 4
HINGE_THRESHOLD = 2.0

def featset_hinge(dt, k, wek_beta, surge_beta):
    base = bt.featset(dt, k, wek_beta, surge_beta)
    if base is None: return None
    rb, frb, rl, frl, wf, sf, burst_b, burst_l, late_b, late_l = base
    hinge_b = max(0.0, frb - HINGE_THRESHOLD)
    hinge_l = max(0.0, frl - HINGE_THRESHOLD)
    return base + [hinge_b, hinge_l]

def fit_ahead_hinge(series, dates, k, wek_beta, surge_beta, weighted=True):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
        target = series.get(dt + k * bt.STEP)
        f = featset_hinge(dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
        W.append(bt.magnitude_weight(target - v) if weighted else 1.0)
    if len(X) < 10: return None
    return bt.fit_ols(X, Y, W)

def predict_ahead_hinge(beta, series, dt, k, wek_beta, surge_beta):
    v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    f = featset_hinge(dt, k, wek_beta, surge_beta)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

def run(use_hinge):
    label = 'WITH hinge rain terms' if use_hinge else 'baseline (current shipped, no hinge)'
    fit_fn = fit_ahead_hinge if use_hinge else bt.fit_ahead
    pred_fn = predict_ahead_hinge if use_hinge else bt.predict_ahead

    wek_beta_ord = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=False)
    wek_beta_st = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=True)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=False)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=True)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=False)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=True)
    beta_h_ord = fit_fn(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_h_ord, weighted=False)
    beta_h_st = fit_fn(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_h_st, weighted=True)
    beta_m_ord = fit_fn(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_m_ord, weighted=False)
    beta_m_st = fit_fn(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_m_st, weighted=True)

    test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
    rows = []
    for dt in test_dates:
        now_date = dt.date()
        target_date = (dt + K * bt.STEP).date()
        actual_now = bt.jesup_daily.get(now_date)
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue
        storm = bt.is_storm_regime(dt)
        if storm:
            h = pred_fn(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
            m = pred_fn(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)
        else:
            h = pred_fn(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
            m = pred_fn(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
        if h is None or m is None: continue
        pred = bt.jesup_translate(h, m) + bt.decayed_bias(bias, K)
        rows.append((dt, actual_target - actual_now, actual_target - pred, storm))

    print(f'=== {label} ===  n={len(rows)}')
    cutoff = 0.15
    rapid = [r for r in rows if abs(r[1]) >= cutoff]
    normal = [r for r in rows if abs(r[1]) < cutoff]
    max_err_rapid = max(abs(r[2]) for r in rapid)
    mean_err_rapid = sum(abs(r[2]) for r in rapid) / len(rapid)
    mean_err_normal = sum(abs(r[2]) for r in normal) / len(normal)
    print(f'  RAPID (n={len(rapid)}):  max|error|={max_err_rapid*12:.1f} in   mean|error|={mean_err_rapid*12:.1f} in')
    print(f'  NORMAL (n={len(normal)}): mean|error|={mean_err_normal*12:.2f} in')
    worst = sorted(rows, key=lambda r: -abs(r[2]))[:5]
    for dt, chg, err, storm in worst:
        print(f'    {dt}  realized_change={chg:+.2f}ft  error={err*12:+.1f} in  regime={"STORM" if storm else "ordinary"}')
    print()

run(False)
run(True)
