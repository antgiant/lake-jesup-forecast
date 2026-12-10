"""Diagnosed: for Fay, weighted(storm) Harney prediction overshoots to 12.29 ft vs actual ~10.95
(stays nearly flat the whole 8-day window) while UNWEIGHTED gives 11.71 - still high, but far
less damaging once blended through jesup_translate (miss -0.02 vs -0.41). Hypothesis: Harney is
the slow, far-upstream, smoothly-responding gauge - the magnitude-weighted fit (tuned to let
abrupt, large-magnitude days dominate, which is right for Monroe's faster local response) may be
a systematically poor fit for Harney's own dynamics regardless of regime. Test: force Harney to
ALWAYS use unweighted/ordinary coefficients, keep Monroe's regime switch as-is, across all 5
events + general RMSE - does this help Fay without hurting Milton/Ian (which currently depend on
weighted fitting)?
"""
import datetime
import backtest_personal2 as bt

K = bt.K

def run(harney_always_unweighted):
    print(f'=== harney_always_unweighted={harney_always_unweighted} ===')
    misses = []
    for date_str, label, win in bt.events:
        peak_date = bt.peak_dates[label]
        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * bt.STEP
        excl = [bt.exclude_window_for(peak_date)]
        train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]
        storm = bt.is_storm_regime(issue_dt)
        m_weighted = storm
        h_weighted = False if harney_always_unweighted else storm

        wek_beta_h = bt.wekiva_stage1_beta(K, excl, weighted=h_weighted)
        wek_beta_m = bt.wekiva_stage1_beta(K, excl, weighted=m_weighted)
        surge_beta_h = bt.surge_stage1_beta(bt.harney, K, excl, weighted=h_weighted)
        surge_beta_m = bt.surge_stage1_beta(bt.monroe, K, excl, weighted=m_weighted)
        beta_h = bt.fit_ahead(bt.harney, train_dates, K, wek_beta_h, surge_beta_h, weighted=h_weighted)
        beta_m = bt.fit_ahead(bt.monroe, train_dates, K, wek_beta_m, surge_beta_m, weighted=m_weighted)
        h = bt.predict_ahead(beta_h, bt.harney, issue_dt, K, wek_beta_h, surge_beta_h)
        m = bt.predict_ahead(beta_m, bt.monroe, issue_dt, K, wek_beta_m, surge_beta_m)
        if h is None or m is None:
            print(f'  {label}: missing'); continue
        pred = bt.jesup_translate(h, m)
        actual = bt.jesup_daily[peak_date]
        misses.append((label, actual - pred))
        print(f'  {label:<10} storm={storm} actual={actual:.2f} pred={pred:.2f} miss={actual-pred:+.2f}')
    if misses:
        print(f'  mean|miss| = {sum(abs(m) for _, m in misses)/len(misses):.3f}')

    excl2022 = bt.EXCLUDE_2022
    storm_2022 = None  # per-issue-time below
    wek_beta_h_ord = bt.wekiva_stage1_beta(K, excl2022, weighted=False)
    wek_beta_m_ord = bt.wekiva_stage1_beta(K, excl2022, weighted=False)
    wek_beta_h_st = bt.wekiva_stage1_beta(K, excl2022, weighted=True)
    wek_beta_m_st = bt.wekiva_stage1_beta(K, excl2022, weighted=True)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, excl2022, weighted=False)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, excl2022, weighted=False)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, K, excl2022, weighted=True)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, K, excl2022, weighted=True)
    beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_h_ord, surge_beta_h_ord, weighted=False)
    beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_m_ord, surge_beta_m_ord, weighted=False)
    beta_h_st = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_h_st, surge_beta_h_st, weighted=True)
    beta_m_st = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_m_st, surge_beta_m_st, weighted=True)

    test2022 = [dt for dt in bt.all_dates if dt.year == 2022]
    errs = []
    for dt in test2022:
        target_date = (dt + K * bt.STEP).date()
        actual = bt.jesup_daily.get(target_date)
        if actual is None: continue
        storm = bt.is_storm_regime(dt)
        m_weighted = storm
        h_weighted = False if harney_always_unweighted else storm
        if h_weighted:
            h = bt.predict_ahead(beta_h_st, bt.harney, dt, K, wek_beta_h_st, surge_beta_h_st)
        else:
            h = bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_h_ord, surge_beta_h_ord)
        if m_weighted:
            m = bt.predict_ahead(beta_m_st, bt.monroe, dt, K, wek_beta_m_st, surge_beta_m_st)
        else:
            m = bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_m_ord, surge_beta_m_ord)
        if h is None or m is None: continue
        errs.append(actual - bt.jesup_translate(h, m))
    if errs:
        rmse = (sum(e*e for e in errs)/len(errs))**0.5
        print(f'  general 2022 RMSE = {rmse:.3f}  n={len(errs)}')
    print()

run(False)  # baseline: current regime-switch behavior (both gauges switch together)
run(True)   # Harney always unweighted, Monroe still regime-switched
