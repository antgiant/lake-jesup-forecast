import sys
import backtest_personal2 as bt
import monroe_feature_variants as mv

STEPS_PER_DAY = 4
CUTOFF_RATE = 0.15

variant_name = sys.argv[1] if len(sys.argv) > 1 else 'B_head_diff_now_and_trend'
variant_fn = mv.VARIANTS[variant_name]

def predict_hybrid(dt, k, betas):
    (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
     beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st) = betas
    h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
    h_st = bt.predict_ahead(beta_h_st, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
    m_ord = mv.predict_monroe_ext(variant_fn, beta_m_ord, dt, k, wek_beta_ord, surge_beta_m_ord)
    m_st = mv.predict_monroe_ext(variant_fn, beta_m_st, dt, k, wek_beta_st, surge_beta_m_st)
    if None in (h_ord, h_st, m_ord, m_st): return None
    if k <= bt.DAY1_STEPS:
        blend = 1.0 if bt.is_storm_regime(dt) else 0.0
    else:
        h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
        severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
        blend = 0.0 if severity <= bt.BLEND_LOW else (
            1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return h, m

print(f'=== variant: {variant_name} ===')
for day in range(1, 9):
    k = day * STEPS_PER_DAY
    wek_beta_ord = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=False)
    wek_beta_st = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=True)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=False)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=True)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=False)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=True)
    beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_h_ord, weighted=False)
    beta_h_st = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_h_st, weighted=True)
    beta_m_ord = mv.fit_monroe_ext(variant_fn, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_m_ord, weighted=False)
    beta_m_st = mv.fit_monroe_ext(variant_fn, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_m_st, weighted=True)
    betas = (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
              beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st)

    test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
    rows = []
    for dt in test_dates:
        now_date = dt.date()
        target_date = (dt + k * bt.STEP).date()
        actual_now = bt.jesup_daily.get(now_date)
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue
        pred_hm = predict_hybrid(dt, k, betas)
        if pred_hm is None: continue
        pred = bt.jesup_translate(*pred_hm) + bt.decayed_bias(bias, k)
        rows.append((actual_target - actual_now, actual_target - pred))

    cutoff = CUTOFF_RATE * day
    rapid = [r for r in rows if abs(r[0]) >= cutoff]
    normal = [r for r in rows if abs(r[0]) < cutoff]
    max_rapid = max(abs(r[1]) for r in rapid) if rapid else None
    mean_rapid = sum(abs(r[1]) for r in rapid) / len(rapid) if rapid else None
    mean_normal = sum(abs(r[1]) for r in normal) / len(normal) if normal else None
    print(f'day {day}: rapid_max={max_rapid*12:.1f}in  rapid_mean={mean_rapid*12:.1f}in  normal_mean={mean_normal*12:.2f}in')
