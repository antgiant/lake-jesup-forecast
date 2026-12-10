"""Test the discharge-trend feature at SHORT lead times specifically, not just K=36 (9 days).
The actual problem motivating this (Personal 2.0 responding slower than NWS) shows up in the
first few days, not at day 9 - if discharge is a useful leading indicator, that's where it
should matter most. Compares general 2022 RMSE with vs without the discharge-trend feature at
K=4 (1 day), 8 (2 days), 12 (3 days), 20 (5 days), 36 (9 days)."""
import backtest_personal2 as b2

def featset_no_discharge(dt, k, wek_beta, surge_beta):
    rb, frb = b2.trailing_sum(b2.basin, dt), b2.future_sum(b2.basin, dt, k)
    rl, frl = b2.trailing_sum(b2.local, dt), b2.future_sum(b2.local, dt, k)
    wf = b2.wekiva_forecast(wek_beta, dt, k)
    sf = b2.surge_forecast(surge_beta, dt, k)
    burst_b = b2.future_max24h(b2.basin, dt, k)
    burst_l = b2.future_max24h(b2.local, dt, k)
    if None in (rb, frb, rl, frl, wf, sf): return None
    return [rb, frb, rl, frl, wf, sf, burst_b, burst_l]

def fit_ahead_no_discharge(series, dates, k, wek_beta, surge_beta):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = series.get(dt), series.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
        target = series.get(dt + k * b2.STEP)
        f = featset_no_discharge(dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target); W.append(b2.magnitude_weight(target - v))
    if len(X) < 10: return None
    return b2.fit_ols(X, Y, W)

def predict_ahead_no_discharge(beta, series, dt, k, wek_beta, surge_beta):
    v, v1 = series.get(dt), series.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
    f = featset_no_discharge(dt, k, wek_beta, surge_beta)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(bb * x for bb, x in zip(beta[1:], xs))

test2022 = [dt for dt in b2.all_dates if dt.year == 2022]

print(f'{"K":>4}{"days":>7}{"RMSE no-discharge":>20}{"RMSE with-discharge":>22}')
for K in [4, 8, 12, 20, 28, 36]:
    wek_beta = b2.wekiva_stage1_beta(K, b2.EXCLUDE_2022)
    surge_beta_h = b2.surge_stage1_beta(b2.harney, K, b2.EXCLUDE_2022)
    surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, b2.EXCLUDE_2022)

    beta_h_nd = fit_ahead_no_discharge(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h)
    beta_m_nd = fit_ahead_no_discharge(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m)
    beta_h_d = b2.fit_ahead(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h, b2.harney_discharge)
    beta_m_d = b2.fit_ahead(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m, b2.monroe_discharge)

    errs_nd, errs_d = [], []
    for dt in test2022:
        target_date = (dt + K * b2.STEP).date()
        actual = b2.jesup_daily.get(target_date)
        if actual is None: continue
        h_nd = predict_ahead_no_discharge(beta_h_nd, b2.harney, dt, K, wek_beta, surge_beta_h)
        m_nd = predict_ahead_no_discharge(beta_m_nd, b2.monroe, dt, K, wek_beta, surge_beta_m)
        h_d = b2.predict_ahead(beta_h_d, b2.harney, dt, K, wek_beta, surge_beta_h, b2.harney_discharge)
        m_d = b2.predict_ahead(beta_m_d, b2.monroe, dt, K, wek_beta, surge_beta_m, b2.monroe_discharge)
        if None not in (h_nd, m_nd):
            errs_nd.append(actual - b2.jesup_translate(h_nd, m_nd))
        if None not in (h_d, m_d):
            errs_d.append(actual - b2.jesup_translate(h_d, m_d))
    rmse_nd = (sum(e*e for e in errs_nd)/len(errs_nd))**0.5
    rmse_d = (sum(e*e for e in errs_d)/len(errs_d))**0.5
    print(f'{K:>4}{K/4:>7.2f}{rmse_nd:>20.4f}{rmse_d:>22.4f}')
