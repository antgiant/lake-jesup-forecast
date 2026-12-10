"""Idea #3: a rainfall RATE-OF-CHANGE/acceleration feature, distinct from late_window_rain (which
targets rain landing late in the window) - does knowing "today's rain is way more than
yesterday's" help, specifically for sudden-onset events like Ian where Harney/Monroe's own trend
was still completely flat right before the rise began? Tested as an EXTRA feature alongside the
existing featset (not replacing anything), at K=4 (1 day, the user's explicitly prioritized
horizon) across the full 2022 holdout - not just Ian - using the same day1 rapid/normal split
daily_breakdown_all_days.py uses.
"""
import datetime
import backtest_personal2 as bt

K = 4

def rain_accel(series, dt):
    """Last 24h total minus the prior 24h total - a day-over-day acceleration signal, built only
    from already-known PAST rain (not future/forecast), distinct from every existing feature."""
    last24 = bt.trailing_sum(series, dt, steps=4)
    prior24 = bt.trailing_sum(series, dt - 4 * bt.STEP, steps=4)
    if last24 is None or prior24 is None: return None
    return last24 - prior24

def featset_ext(dt, k, wek_beta, surge_beta):
    base = bt.featset(dt, k, wek_beta, surge_beta)
    if base is None: return None
    ab, al = rain_accel(bt.basin, dt), rain_accel(bt.local, dt)
    if ab is None or al is None: return None
    return base + [ab, al]

def fit_ext(series, dates, k, wek_beta, surge_beta, weighted):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
        target = series.get(dt + k * bt.STEP)
        f = featset_ext(dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
        W.append(bt.magnitude_weight(target - v) if weighted else 1.0)
    if len(X) < 10: return None
    return bt.fit_ols(X, Y, W)

def predict_ext(beta, series, dt, k, wek_beta, surge_beta):
    v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    f = featset_ext(dt, k, wek_beta, surge_beta)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

wek_beta_ord = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=False)
wek_beta_st = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=True)
surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=False)
surge_beta_h_st = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=True)
surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=False)
surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=True)

beta_h_ord = fit_ext(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_h_ord, False)
beta_h_st = fit_ext(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_h_st, True)
beta_m_ord = fit_ext(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_m_ord, False)
beta_m_st = fit_ext(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_m_st, True)

CUTOFF = 0.15
test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
rows = []
ian_rows = []
for dt in test_dates:
    now_date = dt.date()
    target_date = (dt + K * bt.STEP).date()
    actual_now = bt.jesup_daily.get(now_date)
    actual_target = bt.jesup_daily.get(target_date)
    bias = bt.live_bias(dt)
    if actual_now is None or actual_target is None or bias is None: continue
    h_ord = predict_ext(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
    h_st = predict_ext(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
    m_ord = predict_ext(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
    m_st = predict_ext(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)
    if None in (h_ord, h_st, m_ord, m_st): continue
    blend = 1.0 if bt.is_storm_regime(dt) else 0.0
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    pred = bt.jesup_translate(h, m) + bt.decayed_bias(bias, K)
    err = actual_target - pred
    rows.append((dt, actual_target - actual_now, err))
    if datetime.date(2022, 9, 25) <= dt.date() <= datetime.date(2022, 9, 30):
        ian_rows.append((dt, err))

rapid = [r for r in rows if abs(r[1]) >= CUTOFF]
normal = [r for r in rows if abs(r[1]) < CUTOFF]
print(f'WITH rain acceleration feature (K=4, day 1):')
print(f'  RAPID max|err|={max(abs(r[2]) for r in rapid)*12:.1f}in  mean={sum(abs(r[2]) for r in rapid)/len(rapid)*12:.1f}in')
print(f'  NORMAL mean|err|={sum(abs(r[2]) for r in normal)/len(normal)*12:.2f}in')
print(f'  (baseline, no accel feature: RAPID max=17.2in mean=2.1in, NORMAL mean=0.34in)')
print('\nIan-window issue times:')
for dt, err in ian_rows:
    print(f'  {dt}  err={err*12:+.1f}in')
