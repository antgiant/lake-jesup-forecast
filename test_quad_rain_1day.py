"""Diagnosed (diagnose_1day_onset_miss.py) the 20.7-inch 1-day miss at Ian's onset: at issue time
2022-09-28 00:00, Harney/Monroe were still essentially flat (trend ~0.01-0.02 ft/day - the storm
hadn't visibly moved the gauges yet) but future_local rain was already a massive 6.52 in/day and
future_basin 3.875 in/day - both clearly visible to the model (detected as STORM regime) yet it
still predicted way under. Hypothesis: the response to rain is NONLINEAR in rain INTENSITY at
the extreme tail (a record single-day rain total causing disproportionately more runoff than a
per-inch linear coefficient captures, e.g. flash-flood-like behavior vs. normal infiltration) -
not the basin-level or soil-moisture nonlinearities already tested and rejected earlier this
session. Test: add future_local^2 and future_basin^2 as extra features (standard polynomial
expansion - lets OLS fit an effectively-quadratic response curve) at K=4 (the user's actual
1-day target), checking the RAPID-RISE max error (the number against the 3-inch target) without
regressing the NORMAL mean error (against the 0.25-inch target).
"""
import datetime
import backtest_personal2 as bt

K = 4

HINGE_THRESHOLD = 2.0  # ~p99 of 1-day future rain (see distribution check) - squares blew up
                        # numerically (collinear with the linear term, see commit history); a
                        # hinge only deviates from zero above this threshold, far better
                        # conditioned, same style as this project's other threshold features.

def featset_quad(dt, k, wek_beta, surge_beta):
    base = bt.featset(dt, k, wek_beta, surge_beta)
    if base is None: return None
    rb, frb, rl, frl, wf, sf, burst_b, burst_l, late_b, late_l = base
    hinge_b = max(0.0, frb - HINGE_THRESHOLD)
    hinge_l = max(0.0, frl - HINGE_THRESHOLD)
    return base + [hinge_b, hinge_l]

def fit_ahead_quad(series, dates, k, wek_beta, surge_beta, weighted=True):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
        target = series.get(dt + k * bt.STEP)
        f = featset_quad(dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
        W.append(bt.magnitude_weight(target - v) if weighted else 1.0)
    if len(X) < 10: return None
    return bt.fit_ols(X, Y, W)

def predict_ahead_quad(beta, series, dt, k, wek_beta, surge_beta):
    v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    f = featset_quad(dt, k, wek_beta, surge_beta)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

def run(use_quad):
    label = 'WITH quad rain terms' if use_quad else 'baseline (no quad terms)'
    fit_fn = fit_ahead_quad if use_quad else bt.fit_ahead
    pred_fn = predict_ahead_quad if use_quad else bt.predict_ahead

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
        if actual_now is None or actual_target is None: continue
        storm = bt.is_storm_regime(dt)
        if storm:
            h = pred_fn(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
            m = pred_fn(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)
        else:
            h = pred_fn(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
            m = pred_fn(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
        if h is None or m is None: continue
        pred = bt.jesup_translate(h, m)
        rows.append((dt, actual_target - actual_now, actual_target - pred, storm))

    print(f'=== {label} ===  n={len(rows)}')
    cutoff = 0.15
    rapid = [r for r in rows if abs(r[1]) >= cutoff]
    normal = [r for r in rows if abs(r[1]) < cutoff]
    max_err_rapid = max(abs(r[2]) for r in rapid)
    mean_err_normal = sum(abs(r[2]) for r in normal) / len(normal)
    print(f'  RAPID (n={len(rapid)}):  max|error|={max_err_rapid:.3f} ft ({max_err_rapid*12:.1f} in)')
    print(f'  NORMAL (n={len(normal)}): mean|error|={mean_err_normal:.3f} ft ({mean_err_normal*12:.2f} in)')
    worst = sorted(rows, key=lambda r: -abs(r[2]))[:5]
    for dt, chg, err, storm in worst:
        print(f'    {dt}  realized_change={chg:+.2f}  error={err:+.3f} ft ({err*12:+.1f} in)  regime={"STORM" if storm else "ordinary"}')
    print()

run(False)
run(True)
