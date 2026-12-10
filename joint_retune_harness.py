"""Reusable harness for the joint re-tune (new translate formula + bias-decay half-life +
blend thresholds). Import this and call sweep_half_life()/sweep_blend()/run_full_metrics() with
whatever parameters are being tested this round - avoids rewriting the fit/predict plumbing for
each stage of the coordinate descent.
"""
import backtest_personal2 as bt

STEPS_PER_DAY = 4
CUTOFF_RATE = 0.15

# New translate formula, validated out-of-sample in check_translate_refit_holdout.py (fit on
# TRAIN_2022_EXCLUDED, using the 6-hourly-instantaneous-vs-same-day convention that matches how
# this project's own pipeline actually applies it).
NEW_JB0, NEW_JBH, NEW_JBM, NEW_JBI = -0.982742, 0.155025, 0.856449, 0.002712

def apply_translate():
    bt.JB0, bt.JBH, bt.JBM, bt.JBI = NEW_JB0, NEW_JBH, NEW_JBM, NEW_JBI

_beta_cache = {}
def get_betas(k):
    if k not in _beta_cache:
        wek_beta_ord = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=False)
        wek_beta_st = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=True)
        surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=False)
        surge_beta_h_st = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=True)
        surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=False)
        surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=True)
        beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_h_ord, weighted=False)
        beta_h_st = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_h_st, weighted=True)
        beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_m_ord, weighted=False)
        beta_m_st = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_m_st, weighted=True)
        _beta_cache[k] = (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
                           beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st)
    return _beta_cache[k]

def predict_hybrid(dt, k, betas, blend_low, blend_high):
    (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
     beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st) = betas
    h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
    h_st = bt.predict_ahead(beta_h_st, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
    m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
    m_st = bt.predict_ahead(beta_m_st, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
    if None in (h_ord, h_st, m_ord, m_st): return None
    if k <= bt.DAY1_STEPS:
        blend = 1.0 if bt.is_storm_regime(dt) else 0.0
    else:
        h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
        severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
        blend = 0.0 if severity <= blend_low else (
            1.0 if severity >= blend_high else (severity - blend_low) / (blend_high - blend_low))
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return h, m

def run_day(day, half_life, blend_low, blend_high):
    k = day * STEPS_PER_DAY
    betas = get_betas(k)
    decay = (lambda b: b) if half_life is None else (lambda b: b * 0.5 ** ((k / STEPS_PER_DAY) / half_life))

    test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
    rows = []
    for dt in test_dates:
        now_date = dt.date()
        target_date = (dt + k * bt.STEP).date()
        actual_now = bt.jesup_daily.get(now_date)
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue
        pred_hm = predict_hybrid(dt, k, betas, blend_low, blend_high)
        if pred_hm is None: continue
        pred = bt.jesup_translate(*pred_hm) + decay(bias)
        rows.append((actual_target - actual_now, actual_target - pred))

    cutoff = CUTOFF_RATE * day
    rapid = [r for r in rows if abs(r[0]) >= cutoff]
    normal = [r for r in rows if abs(r[0]) < cutoff]
    max_rapid = max(abs(r[1]) for r in rapid) if rapid else None
    mean_rapid = sum(abs(r[1]) for r in rapid) / len(rapid) if rapid else None
    mean_normal = sum(abs(r[1]) for r in normal) / len(normal) if normal else None
    return max_rapid, mean_rapid, mean_normal

def run_full(half_life, blend_low, blend_high, days=range(1, 9), label=''):
    print(f'--- {label} (half_life={half_life}, blend={blend_low}/{blend_high}) ---')
    for day in days:
        mx, mn_r, mn_n = run_day(day, half_life, blend_low, blend_high)
        print(f'  day {day}: rapid_max={mx*12:.1f}in  rapid_mean={mn_r*12:.1f}in  normal_mean={mn_n*12:.2f}in')
