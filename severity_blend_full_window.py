"""Decide the per-k vs per-trajectory architecture question for the delta-severity blend by
testing it PROPERLY across the whole 8-day window (not just K=32), producing the day-by-day
table format now wanted for reports. Per-k severity (recomputed at each lead time from that
lead time's own unweighted-predicted delta) is more principled than a single trajectory-wide
decision, and costs nothing extra at bake time (both STORM/ORDINARY coefficient sets already
exist for every k) - just blends the two predictions' OUTPUT at each k instead of switching.

Reuses the (low=1.0, high=2.5) blend-ramp bounds found best in the single-k=32 sweep
(test_delta_severity_blend.py). Evaluates every day 1-8 (k=4,8,...,32) for all 5 events plus
general 2022 RMSE at each day, against the current regime-hybrid (binary switch) baseline -
both with the bias anchor correctly applied throughout.
"""
import datetime
import backtest_personal2 as bt

DAYS = list(range(1, 9))  # 1..8 days
STEPS_PER_DAY = 4
LOW, HIGH = 1.0, 2.5

def fit_both(series, dates, k, wek_beta_ord, wek_beta_st, surge_beta_ord, surge_beta_st):
    beta_ord = bt.fit_ahead(series, dates, k, wek_beta_ord, surge_beta_ord, weighted=False)
    beta_st = bt.fit_ahead(series, dates, k, wek_beta_st, surge_beta_st, weighted=True)
    return beta_ord, beta_st

def severity_blend_predict(dt, k, betas):
    (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
     beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st) = betas
    h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
    h_st = bt.predict_ahead(beta_h_st, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
    m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
    m_st = bt.predict_ahead(beta_m_st, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
    if None in (h_ord, h_st, m_ord, m_st): return None
    h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
    severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
    blend = 0.0 if severity <= LOW else (1.0 if severity >= HIGH else (severity - LOW) / (HIGH - LOW))
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return h, m

def regime_hybrid_predict_bias(dt, k, betas):
    (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
     beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st) = betas
    storm = bt.is_storm_regime(dt)
    if storm:
        h = bt.predict_ahead(beta_h_st, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
        m = bt.predict_ahead(beta_m_st, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
    else:
        h = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
        m = bt.predict_ahead(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
    if h is None or m is None: return None
    return h, m

print('=== Per-event miss by day-out, both approaches (bias anchor applied) ===\n')
event_results = {label: {} for _, label, _ in bt.events}
for date_str, label, win in bt.events:
    peak_date = bt.peak_dates[label]
    for day in DAYS:
        k = day * STEPS_PER_DAY
        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - k * bt.STEP
        excl = [bt.exclude_window_for(peak_date)]
        train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]
        wek_beta_ord = bt.wekiva_stage1_beta(k, excl, weighted=False)
        wek_beta_st = bt.wekiva_stage1_beta(k, excl, weighted=True)
        surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, k, excl, weighted=False)
        surge_beta_h_st = bt.surge_stage1_beta(bt.harney, k, excl, weighted=True)
        surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, k, excl, weighted=False)
        surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, k, excl, weighted=True)
        beta_h_ord, beta_h_st = fit_both(bt.harney, train_dates, k, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st)
        beta_m_ord, beta_m_st = fit_both(bt.monroe, train_dates, k, wek_beta_ord, wek_beta_st, surge_beta_m_ord, surge_beta_m_st)
        betas = (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
                  beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st)
        bias = bt.live_bias(issue_dt)
        actual = bt.jesup_daily.get(peak_date)
        if bias is None or actual is None:
            event_results[label][day] = (None, None)
            continue
        rh = regime_hybrid_predict_bias(issue_dt, k, betas)
        sb = severity_blend_predict(issue_dt, k, betas)
        miss_rh = (actual - (bt.jesup_translate(*rh) + bias)) if rh else None
        miss_sb = (actual - (bt.jesup_translate(*sb) + bias)) if sb else None
        event_results[label][day] = (miss_rh, miss_sb)
    print(f'{label} done', flush=True)

print('\n=== TABLE: miss (ft) by day-out, [regime-hybrid / severity-blend] per event ===')
header = f'{"day":<5}' + ''.join(f'{lbl:>22}' for _, lbl, _ in bt.events)
print(header)
for day in DAYS:
    row = f'{day:<5}'
    for _, lbl, _ in bt.events:
        rh, sb = event_results[lbl].get(day, (None, None))
        cell = f'{rh:+.2f}/{sb:+.2f}' if rh is not None and sb is not None else 'n/a'
        row += f'{cell:>22}'
    print(row)
