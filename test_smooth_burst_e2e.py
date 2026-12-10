"""End-to-end test: swap the hard future_max24h() burst feature for the smooth top2-mean-of-24h-
windows candidate (found to correlate with forecast error at least as well as the hard max in
test_smooth_burst_correlation.py, at both K=16 and K=32), refit, and backtest on the project's
standard day-by-day rapid/normal metrics across days 1-8 (same convention as every other test
this session). Current shipped burst feature stays as the baseline for comparison.
"""
import backtest_personal2 as bt

STEPS_PER_DAY = 4
CUTOFF_RATE = 0.15

def top2_mean_24h(series, dt, k):
    vals = [series.get(dt + i * bt.STEP) for i in range(1, k + 1)]
    vals = [v for v in vals if v is not None]
    if len(vals) < 4:
        return 0.0
    ws = sorted((sum(vals[i:i+4]) for i in range(len(vals) - 3)), reverse=True)
    top = ws[:2]
    return sum(top) / len(top)

def featset_smooth(dt, k, wek_beta, surge_beta):
    k_qpf = min(k, bt.QPF_HORIZON_STEPS)
    rb, frb = bt.trailing_sum(bt.basin, dt), bt.future_sum(bt.basin, dt, k_qpf)
    rl, frl = bt.trailing_sum(bt.local, dt), bt.future_sum(bt.local, dt, k_qpf)
    wf = bt.wekiva_forecast(wek_beta, dt, k)
    sf = bt.surge_forecast(surge_beta, dt, k)
    burst_b = top2_mean_24h(bt.basin, dt, k_qpf)
    burst_l = top2_mean_24h(bt.local, dt, k_qpf)
    late_b = bt.late_window_rain(bt.basin, dt, k)
    late_l = bt.late_window_rain(bt.local, dt, k)
    if None in (rb, frb, rl, frl, wf, sf): return None
    return [rb, frb, rl, frl, wf, sf, burst_b, burst_l, late_b, late_l]

def fit_ahead_smooth(series, dates, k, wek_beta, surge_beta, weighted=True):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
        target = series.get(dt + k * bt.STEP)
        f = featset_smooth(dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
        W.append(bt.magnitude_weight(target - v) if weighted else 1.0)
    if len(X) < 10: return None
    return bt.fit_ols(X, Y, W)

def predict_ahead_smooth(beta, series, dt, k, wek_beta, surge_beta):
    v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    f = featset_smooth(dt, k, wek_beta, surge_beta)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

for mode in ('CURRENT (hard max24h)', 'SMOOTH (top2 mean)'):
    print(f'\n########## {mode} ##########')
    fit_fn = bt.fit_ahead if mode.startswith('CURRENT') else fit_ahead_smooth
    pred_fn = bt.predict_ahead if mode.startswith('CURRENT') else predict_ahead_smooth

    for day in range(1, 9):
        k = day * STEPS_PER_DAY
        wek_beta_ord = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=False)
        wek_beta_st = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=True)
        surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=False)
        surge_beta_h_st = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=True)
        surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=False)
        surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=True)
        beta_h_ord = fit_fn(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_h_ord, weighted=False)
        beta_h_st = fit_fn(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_h_st, weighted=True)
        beta_m_ord = fit_fn(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_m_ord, weighted=False)
        beta_m_st = fit_fn(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_m_st, weighted=True)

        test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
        rows = []
        for dt in test_dates:
            now_date = dt.date()
            target_date = (dt + k * bt.STEP).date()
            actual_now = bt.jesup_daily.get(now_date)
            actual_target = bt.jesup_daily.get(target_date)
            bias = bt.live_bias(dt)
            if actual_now is None or actual_target is None or bias is None: continue
            h_ord = pred_fn(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
            h_st = pred_fn(beta_h_st, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
            m_ord = pred_fn(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
            m_st = pred_fn(beta_m_st, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
            if None in (h_ord, h_st, m_ord, m_st): continue
            if k <= bt.DAY1_STEPS:
                blend = 1.0 if bt.is_storm_regime(dt) else 0.0
            else:
                h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
                severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
                blend = 0.0 if severity <= bt.BLEND_LOW else (
                    1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))
            h = blend * h_st + (1 - blend) * h_ord
            m = blend * m_st + (1 - blend) * m_ord
            pred = bt.jesup_translate(h, m) + bt.decayed_bias(bias, k)
            rows.append((actual_target - actual_now, actual_target - pred))

        cutoff = CUTOFF_RATE * day
        rapid = [r for r in rows if abs(r[0]) >= cutoff]
        normal = [r for r in rows if abs(r[0]) < cutoff]
        mx = max(abs(r[1]) for r in rapid)
        mn_r = sum(abs(r[1]) for r in rapid) / len(rapid)
        mn_n = sum(abs(r[1]) for r in normal) / len(normal)
        print(f'day {day}: rapid_max={mx*12:>6.1f}in  rapid_mean={mn_r*12:>5.1f}in  normal_mean={mn_n*12:>5.2f}in')

# --- named-storm single-point check, mirroring this project's own storm mean|miss| convention ---
print('\n########## Named-storm peak miss, K=32 (8 days), both feature versions ##########')
for mode in ('CURRENT (hard max24h)', 'SMOOTH (top2 mean)'):
    fit_fn = bt.fit_ahead if mode.startswith('CURRENT') else fit_ahead_smooth
    pred_fn = bt.predict_ahead if mode.startswith('CURRENT') else predict_ahead_smooth
    K = 32
    print(f'-- {mode} --')
    for date_str, label, win in bt.events:
        peak_date = bt.peak_dates[label]
        issue_dt = __import__('datetime').datetime.combine(peak_date, __import__('datetime').time(12)) - K * bt.STEP
        excl = [bt.exclude_window_for(peak_date)]
        train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]
        wek_beta_ord = bt.wekiva_stage1_beta(K, excl, weighted=False)
        wek_beta_st = bt.wekiva_stage1_beta(K, excl, weighted=True)
        surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, excl, weighted=False)
        surge_beta_h_st = bt.surge_stage1_beta(bt.harney, K, excl, weighted=True)
        surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, excl, weighted=False)
        surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, K, excl, weighted=True)
        beta_h_ord = fit_fn(bt.harney, train_dates, K, wek_beta_ord, surge_beta_h_ord, weighted=False)
        beta_h_st = fit_fn(bt.harney, train_dates, K, wek_beta_st, surge_beta_h_st, weighted=True)
        beta_m_ord = fit_fn(bt.monroe, train_dates, K, wek_beta_ord, surge_beta_m_ord, weighted=False)
        beta_m_st = fit_fn(bt.monroe, train_dates, K, wek_beta_st, surge_beta_m_st, weighted=True)
        bias = bt.live_bias(issue_dt)
        h_ord = pred_fn(beta_h_ord, bt.harney, issue_dt, K, wek_beta_ord, surge_beta_h_ord)
        h_st = pred_fn(beta_h_st, bt.harney, issue_dt, K, wek_beta_st, surge_beta_h_st)
        m_ord = pred_fn(beta_m_ord, bt.monroe, issue_dt, K, wek_beta_ord, surge_beta_m_ord)
        m_st = pred_fn(beta_m_st, bt.monroe, issue_dt, K, wek_beta_st, surge_beta_m_st)
        if None in (h_ord, h_st, m_ord, m_st, bias):
            print(f'  {label}: missing data'); continue
        h_now, m_now = bt.harney.get(issue_dt), bt.monroe.get(issue_dt)
        severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
        blend = 0.0 if severity <= bt.BLEND_LOW else (
            1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))
        h = blend * h_st + (1 - blend) * h_ord
        m = blend * m_st + (1 - blend) * m_ord
        pred = bt.jesup_translate(h, m) + bt.decayed_bias(bias, K)
        actual = bt.jesup_daily[peak_date]
        print(f'  {label}: actual={actual:.2f}ft  pred={pred:.2f}ft  miss={actual-pred:+.3f}ft ({(actual-pred)*12:+.1f}in)')
