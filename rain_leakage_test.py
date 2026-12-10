"""Quantify the rain-forecast leakage: backtesting's future_sum/future_max24h use real
historical rain (perfect hindsight) for the full k-step window, every k up to 56 (14 days). Live
production only has a real QPF forecast out to ~31 steps (7.75 days - NOAA's gridded forecast
horizon, confirmed empirically against the live API: basin_fc covered 2026-11-22 to 2026-11-30,
~7.75 days from the reference bin) and assumes zero additional rain beyond that (see
fetch_rain_forecast_6h's docstring/future_sum's comment in predict_jesup_personal2.py).

This re-fits and re-tests the model with future rain lookups CAPPED at QPF_HORIZON_STEPS
regardless of the true k, simulating what a real forecast issued at dt would actually have had
to work with - an honest, leakage-free comparison against the all-along-reported (oracle) numbers.
"""
import backtest_personal2 as b2

QPF_HORIZON_STEPS = 31  # ~7.75 days, matching the live NOAA QPF grid's empirical horizon

def future_sum_capped(series, dt, k):
    return b2.future_sum(series, dt, min(k, QPF_HORIZON_STEPS))

def future_max24h_capped(series, dt, k):
    return b2.future_max24h(series, dt, min(k, QPF_HORIZON_STEPS))

def wekiva_stage1_beta_capped(k, exclude_windows):
    X, Y, W = [], [], []
    for dt in sorted(b2.wekiva):
        if any(lo <= dt <= hi for lo, hi in exclude_windows): continue
        v, v1 = b2.wekiva.get(dt), b2.wekiva.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
        target = b2.wekiva.get(dt + k * b2.STEP)
        rw, frw = b2.trailing_sum(b2.wekiva_rain, dt), future_sum_capped(b2.wekiva_rain, dt, k)
        if None in (v, v1, target, rw, frw): continue
        X.append([v, v - v1, rw, frw]); Y.append(target); W.append(b2.magnitude_weight(target - v))
    if len(X) < 10: return None
    return b2.fit_ols(X, Y, W)

def wekiva_forecast_capped(beta, dt, k):
    v, v1 = b2.wekiva.get(dt), b2.wekiva.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
    rw, frw = b2.trailing_sum(b2.wekiva_rain, dt), future_sum_capped(b2.wekiva_rain, dt, k)
    if None in (v, v1, rw, frw) or beta is None: return None
    return beta[0] + beta[1]*v + beta[2]*(v-v1) + beta[3]*rw + beta[4]*frw

def featset_capped(dt, k, wek_beta, surge_beta):
    rb, frb = b2.trailing_sum(b2.basin, dt), future_sum_capped(b2.basin, dt, k)
    rl, frl = b2.trailing_sum(b2.local, dt), future_sum_capped(b2.local, dt, k)
    wf = wekiva_forecast_capped(wek_beta, dt, k)
    sf = b2.surge_forecast(surge_beta, dt, k)
    burst_b = future_max24h_capped(b2.basin, dt, k)
    burst_l = future_max24h_capped(b2.local, dt, k)
    if None in (rb, frb, rl, frl, wf, sf): return None
    return [rb, frb, rl, frl, wf, sf, burst_b, burst_l]

def fit_ahead_capped(series, dates, k, wek_beta, surge_beta):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = series.get(dt), series.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
        target = series.get(dt + k * b2.STEP)
        f = featset_capped(dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target); W.append(b2.magnitude_weight(target - v))
    if len(X) < 10: return None
    return b2.fit_ols(X, Y, W)

def predict_ahead_capped(beta, series, dt, k, wek_beta, surge_beta):
    v, v1 = series.get(dt), series.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
    f = featset_capped(dt, k, wek_beta, surge_beta)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(bb * x for bb, x in zip(beta[1:], xs))

test2022 = [dt for dt in b2.all_dates if dt.year == 2022]

print(f'{"K":>4}{"days":>7}{"RMSE oracle (as reported)":>27}{"RMSE honest (capped)":>23}')
for K in [12, 20, 28, 31, 36, 44, 56]:
    wek_beta_o = b2.wekiva_stage1_beta(K, b2.EXCLUDE_2022)
    surge_beta_h = b2.surge_stage1_beta(b2.harney, K, b2.EXCLUDE_2022)
    surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, b2.EXCLUDE_2022)
    beta_h_o = b2.fit_ahead(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta_o, surge_beta_h)
    beta_m_o = b2.fit_ahead(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta_o, surge_beta_m)

    wek_beta_c = wekiva_stage1_beta_capped(K, b2.EXCLUDE_2022)
    beta_h_c = fit_ahead_capped(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta_c, surge_beta_h)
    beta_m_c = fit_ahead_capped(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta_c, surge_beta_m)

    errs_o, errs_c = [], []
    for dt in test2022:
        target_date = (dt + K * b2.STEP).date()
        actual = b2.jesup_daily.get(target_date)
        if actual is None: continue
        h_o = b2.predict_ahead(beta_h_o, b2.harney, dt, K, wek_beta_o, surge_beta_h)
        m_o = b2.predict_ahead(beta_m_o, b2.monroe, dt, K, wek_beta_o, surge_beta_m)
        h_c = predict_ahead_capped(beta_h_c, b2.harney, dt, K, wek_beta_c, surge_beta_h)
        m_c = predict_ahead_capped(beta_m_c, b2.monroe, dt, K, wek_beta_c, surge_beta_m)
        if None not in (h_o, m_o):
            errs_o.append(actual - b2.jesup_translate(h_o, m_o))
        if None not in (h_c, m_c):
            errs_c.append(actual - b2.jesup_translate(h_c, m_c))
    rmse_o = (sum(e*e for e in errs_o)/len(errs_o))**0.5
    rmse_c = (sum(e*e for e in errs_c)/len(errs_c))**0.5
    print(f'{K:>4}{K/4:>7.2f}{rmse_o:>27.4f}{rmse_c:>23.4f}')
