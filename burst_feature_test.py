"""
Test adding a rain-burst-magnitude feature (max 24h rainfall within the future forecast window)
to the Harney/Monroe stage-2 regression, on top of the existing trailing/future rain SUM
features. Motivated by search_rain_bursts.py: across 26,901 ordinary 6-hourly periods (not just
named storms), future_max24h correlates with |forecast error| even more strongly (r=0.443) than
the already-used future rain SUM (r=0.410), while a pure concentration ratio does not (r=0.033) -
so burst MAGNITUDE, not relative burstiness, looks like the missing signal.
"""
import backtest_personal2 as b2
import datetime

STEP = b2.STEP

def future_max24h(series, dt, k):
    vals = [series.get(dt + i * STEP) for i in range(1, k + 1)]
    vals = [v for v in vals if v is not None]
    if len(vals) < 4:
        return 0.0
    best = 0.0
    for i in range(len(vals) - 3):
        best = max(best, sum(vals[i:i+4]))
    return best

def featset_burst(dt, k, wek_beta, surge_beta):
    rb, frb = b2.trailing_sum(b2.basin, dt), b2.future_sum(b2.basin, dt, k)
    rl, frl = b2.trailing_sum(b2.local, dt), b2.future_sum(b2.local, dt, k)
    wf = b2.wekiva_forecast(wek_beta, dt, k)
    sf = b2.surge_forecast(surge_beta, dt, k)
    burst_b = future_max24h(b2.basin, dt, k)
    burst_l = future_max24h(b2.local, dt, k)
    if None in (rb, frb, rl, frl, wf, sf): return None
    return [rb, frb, rl, frl, wf, sf, burst_b, burst_l]

def fit_ahead_burst(series, dates, k, wek_beta, surge_beta):
    X, Y = [], []
    for dt in dates:
        v, v1 = series.get(dt), series.get(dt - b2.TREND_LOOKBACK_STEPS * STEP)
        target = series.get(dt + k * STEP)
        f = featset_burst(dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
    if len(X) < 10: return None
    return b2.fit_ols(X, Y)

def predict_ahead_burst(beta, series, dt, k, wek_beta, surge_beta):
    v, v1 = series.get(dt), series.get(dt - b2.TREND_LOOKBACK_STEPS * STEP)
    f = featset_burst(dt, k, wek_beta, surge_beta)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

K = b2.K
print(f'{"event":<12}{"actual":>8}{"pred (no burst)":>18}{"pred (+burst)":>16}{"miss (no)":>12}{"miss (+burst)":>15}')
misses_no, misses_burst = [], []
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * STEP
    excl = [b2.exclude_window_for(peak_date)]
    train_dates = [dt for dt in b2.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

    wek_beta = b2.wekiva_stage1_beta(K, excl)
    surge_beta_h = b2.surge_stage1_beta(b2.harney, K, excl)
    surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, excl)

    beta_h_no = b2.fit_ahead(b2.harney, train_dates, K, wek_beta, surge_beta_h)
    beta_m_no = b2.fit_ahead(b2.monroe, train_dates, K, wek_beta, surge_beta_m)
    beta_h_b = fit_ahead_burst(b2.harney, train_dates, K, wek_beta, surge_beta_h)
    beta_m_b = fit_ahead_burst(b2.monroe, train_dates, K, wek_beta, surge_beta_m)

    h_no = b2.predict_ahead(beta_h_no, b2.harney, issue_dt, K, wek_beta, surge_beta_h)
    m_no = b2.predict_ahead(beta_m_no, b2.monroe, issue_dt, K, wek_beta, surge_beta_m)
    h_b = predict_ahead_burst(beta_h_b, b2.harney, issue_dt, K, wek_beta, surge_beta_h)
    m_b = predict_ahead_burst(beta_m_b, b2.monroe, issue_dt, K, wek_beta, surge_beta_m)

    actual = b2.jesup_daily[peak_date]
    pred_no = b2.jesup_translate(h_no, m_no) if h_no is not None and m_no is not None else None
    pred_b = b2.jesup_translate(h_b, m_b) if h_b is not None and m_b is not None else None
    miss_no = actual - pred_no if pred_no is not None else None
    miss_b = actual - pred_b if pred_b is not None else None
    if miss_no is not None: misses_no.append((label, miss_no))
    if miss_b is not None: misses_burst.append((label, miss_b))
    print(f'{label:<12}{actual:>8.2f}{pred_no:>18.2f}{pred_b:>16.2f}{miss_no:>+12.2f}{miss_b:>+15.2f}')

print(f'\nmean|miss| (no burst feature)  = {sum(abs(m) for _,m in misses_no)/len(misses_no):.3f}')
print(f'mean|miss| (+burst feature)    = {sum(abs(m) for _,m in misses_burst)/len(misses_burst):.3f}')

print('\n--- general accuracy (2022 held out) ---')
test2022 = [dt for dt in b2.all_dates if dt.year == 2022]
wek_beta = b2.wekiva_stage1_beta(K, b2.EXCLUDE_2022)
surge_beta_h = b2.surge_stage1_beta(b2.harney, K, b2.EXCLUDE_2022)
surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, b2.EXCLUDE_2022)
beta_h_no = b2.fit_ahead(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h)
beta_m_no = b2.fit_ahead(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m)
beta_h_b = fit_ahead_burst(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h)
beta_m_b = fit_ahead_burst(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m)
errs_no, errs_b = [], []
for dt in test2022:
    target_date = (dt + K * STEP).date()
    actual = b2.jesup_daily.get(target_date)
    if actual is None: continue
    h_no = b2.predict_ahead(beta_h_no, b2.harney, dt, K, wek_beta, surge_beta_h)
    m_no = b2.predict_ahead(beta_m_no, b2.monroe, dt, K, wek_beta, surge_beta_m)
    h_b = predict_ahead_burst(beta_h_b, b2.harney, dt, K, wek_beta, surge_beta_h)
    m_b = predict_ahead_burst(beta_m_b, b2.monroe, dt, K, wek_beta, surge_beta_m)
    if h_no is None or m_no is None or h_b is None or m_b is None: continue
    errs_no.append(actual - b2.jesup_translate(h_no, m_no))
    errs_b.append(actual - b2.jesup_translate(h_b, m_b))
rmse_no = (sum(e*e for e in errs_no)/len(errs_no))**0.5
rmse_b = (sum(e*e for e in errs_b)/len(errs_b))**0.5
print(f'general 2022 RMSE (no burst feature) = {rmse_no:.3f}  n={len(errs_no)}')
print(f'general 2022 RMSE (+burst feature)   = {rmse_b:.3f}  n={len(errs_b)}')
