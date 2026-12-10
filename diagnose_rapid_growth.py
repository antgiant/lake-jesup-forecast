"""Rapid-rise MEAN error grows steadily from 2.2in (day1) to 7.1in (day8) while MAX plateaus
around 24-28in from day 2 on - suggesting a growing population of hard cases, not just one
repeating outlier. List every rapid-rise sample (rate-scaled threshold, matching daily_
breakdown_all_days.py) at days 2, 4, 6, 8 with its calendar date, so the pattern (same storms
recurring at different lookback windows vs genuinely new/different events) is visible directly.
"""
import datetime
import backtest_personal2 as bt

STEPS_PER_DAY = 4
CUTOFF_RATE = 0.15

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

for day in (2, 4, 6, 8):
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

    cutoff = CUTOFF_RATE * day
    test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
    rows = []
    for dt in test_dates:
        now_date = dt.date()
        target_date = (dt + k * bt.STEP).date()
        actual_now = bt.jesup_daily.get(now_date)
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue
        realized = actual_target - actual_now
        if abs(realized) < cutoff: continue
        pred_hm = predict_hybrid(dt, k, betas)
        if pred_hm is None: continue
        pred = bt.jesup_translate(*pred_hm) + bias
        rows.append((dt, target_date, realized, actual_target - pred))

    rows.sort(key=lambda r: -abs(r[3]))
    print(f'\n=== day {day} (k={k}): {len(rows)} rapid-rise samples (cutoff={cutoff:.2f} ft), worst 15 ===')
    print(f'{"issue_dt":<22}{"target_date":<13}{"realized":>10}{"error(ft)":>11}{"error(in)":>11}')
    for dt, target_date, realized, err in rows[:15]:
        print(f'{str(dt):<22}{str(target_date):<13}{realized:>+10.2f}{err:>+11.3f}{err*12:>+11.1f}')
