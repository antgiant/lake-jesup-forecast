"""TREND_LOOKBACK_STEPS=4 (24h) is used UNIFORMLY for every k, chosen for the long-horizon (8-day)
model to avoid noise amplification when extrapolated far. At k=4 (1 day) specifically, that
tradeoff may not apply - a fresher trend reading might reduce routine noise in the NORMAL bucket
(now 0.37 in mean error after the bias-anchor fix) without needing to extrapolate it far at all.
Test lookback=1 (6h) and 2 (12h) against the current 4 (24h), with the bias anchor applied
correctly this time, on both NORMAL mean error and RAPID max error.
"""
import datetime
import backtest_personal2 as bt

K = 4

def harney_feats_lb(dt, k, wek_beta, surge_beta, lb):
    v, v1 = bt.harney.get(dt), bt.harney.get(dt - lb * bt.STEP)
    if v is None or v1 is None: return None
    rest = bt.featset(dt, k, wek_beta, surge_beta)
    if rest is None: return None
    return [v, v - v1] + rest

def fit_lb(series, dates, k, wek_beta, surge_beta, lb, weighted):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = series.get(dt), series.get(dt - lb * bt.STEP)
        target = series.get(dt + k * bt.STEP)
        f = bt.featset(dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
        W.append(bt.magnitude_weight(target - v) if weighted else 1.0)
    if len(X) < 10: return None
    return bt.fit_ols(X, Y, W)

def predict_lb(beta, series, dt, k, wek_beta, surge_beta, lb):
    v, v1 = series.get(dt), series.get(dt - lb * bt.STEP)
    f = bt.featset(dt, k, wek_beta, surge_beta)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

for lb in (1, 2, 4):
    wek_beta_ord = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=False)
    wek_beta_st = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=True)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=False)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=True)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=False)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=True)
    beta_h_ord = fit_lb(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_h_ord, lb, False)
    beta_h_st = fit_lb(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_h_st, lb, True)
    beta_m_ord = fit_lb(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_m_ord, lb, False)
    beta_m_st = fit_lb(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_m_st, lb, True)

    test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
    rows = []
    for dt in test_dates:
        now_date = dt.date()
        target_date = (dt + K * bt.STEP).date()
        actual_now = bt.jesup_daily.get(now_date)
        actual_target = bt.jesup_daily.get(target_date)
        if actual_now is None or actual_target is None: continue
        bias = bt.live_bias(dt)
        if bias is None: continue
        storm = bt.is_storm_regime(dt)
        if storm:
            h = predict_lb(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st, lb)
            m = predict_lb(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st, lb)
        else:
            h = predict_lb(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord, lb)
            m = predict_lb(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord, lb)
        if h is None or m is None: continue
        pred = bt.jesup_translate(h, m) + bias
        rows.append((dt, actual_target - actual_now, actual_target - pred, storm))

    cutoff = 0.15
    rapid = [r for r in rows if abs(r[1]) >= cutoff]
    normal = [r for r in rows if abs(r[1]) < cutoff]
    max_err_rapid = max(abs(r[2]) for r in rapid)
    mean_err_normal = sum(abs(r[2]) for r in normal) / len(normal)
    print(f'lookback={lb} steps ({lb*6}h):  n={len(rows)}  '
          f'NORMAL mean|err|={mean_err_normal*12:.2f} in   RAPID max|err|={max_err_rapid*12:.1f} in')
