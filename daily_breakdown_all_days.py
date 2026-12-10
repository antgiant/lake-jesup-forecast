"""Rapid-rise max error and normal-day mean error, in inches, for every day 1-8 - extending
daily_accuracy_breakdown_v2.py (which only covered day 1) to the full window, using the actual
CURRENT shipped model (day-1 binary / day-2+ severity-blend hybrid, bias anchor applied), across
every ordinary 6-hourly issue time in 2022 (held out from training), classified by each sample's
own REALIZED Jesup change magnitude (ground truth, for evaluation only).
"""
import datetime
import backtest_personal2 as bt

DAYS = list(range(1, 9))
STEPS_PER_DAY = 4
CUTOFF_RATE = 0.15  # ft/day - a FIXED RATE threshold, same meaning at every horizon. Scaled by
# `day` below (CUTOFF_RATE * day) so "rapid rise" means the same thing - at least this much
# AVERAGE daily rate sustained over the whole window - at every k, not "at least this much total
# accumulated change" (which the day-1 threshold reused unscaled would have meant: by day 8, 74%
# of all samples cleared 0.15 ft of TOTAL change simply from ordinary multi-day wet-season drift,
# not from anything fast - a real methodology bug caught before reporting, not a finding).

def predict_hybrid(dt, k, betas):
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
        blend = 0.0 if severity <= bt.BLEND_LOW else (
            1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return h, m

results = {}
for day in DAYS:
    k = day * STEPS_PER_DAY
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
    results[day] = (max_rapid, mean_rapid, mean_normal, len(rapid), len(normal))
    print(f'day {day}: rapid_max={max_rapid*12:.1f}in  rapid_mean={mean_rapid*12:.1f}in  '
          f'normal_mean={mean_normal*12:.2f}in  (n_rapid={len(rapid)}, n_normal={len(normal)})', flush=True)

print('\n=== TABLE: rapid-rise max error and normal-day mean error, in inches, by day-out ===')
print(f'{"day":<5}{"rapid max (in)":>16}{"rapid mean (in)":>17}{"normal mean (in)":>18}')
for day in DAYS:
    mx, mn_r, mn_n, nr, nn = results[day]
    print(f'{day:<5}{mx*12:>16.1f}{mn_r*12:>17.1f}{mn_n*12:>18.2f}')
