"""Idea #3: BLEND_LOW/BLEND_HIGH (currently 1.0/2.5 ft) were tuned before the bias-decay fix
existed - the error surface they were optimized against has shifted. Re-sweep against the full
day-by-day metrics (days 2+, where this blend applies) with bias-decay now in place.
"""
import backtest_personal2 as bt

STEPS_PER_DAY = 4
CUTOFF_RATE = 0.15
COMBOS = [(0.1, 0.5), (0.0, 0.25), (0.0, 0.5), (0.05, 0.2), (0.0, 0.1), (0.0, 0.05)]

def run_combo(blend_low, blend_high):
    print(f'\n--- BLEND_LOW={blend_low}, BLEND_HIGH={blend_high} ---')
    for day in range(2, 9):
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

        test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
        rows = []
        for dt in test_dates:
            now_date = dt.date()
            target_date = (dt + k * bt.STEP).date()
            actual_now = bt.jesup_daily.get(now_date)
            actual_target = bt.jesup_daily.get(target_date)
            bias = bt.live_bias(dt)
            if actual_now is None or actual_target is None or bias is None: continue
            h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
            h_st = bt.predict_ahead(beta_h_st, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
            m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
            m_st = bt.predict_ahead(beta_m_st, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
            if None in (h_ord, h_st, m_ord, m_st): continue
            h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
            severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
            blend = 0.0 if severity <= blend_low else (
                1.0 if severity >= blend_high else (severity - blend_low) / (blend_high - blend_low))
            h = blend * h_st + (1 - blend) * h_ord
            m = blend * m_st + (1 - blend) * m_ord
            pred = bt.jesup_translate(h, m) + bt.decayed_bias(bias, k)
            rows.append((actual_target - actual_now, actual_target - pred))

        cutoff = CUTOFF_RATE * day
        rapid = [r for r in rows if abs(r[0]) >= cutoff]
        normal = [r for r in rows if abs(r[0]) < cutoff]
        max_rapid = max(abs(r[1]) for r in rapid) if rapid else None
        mean_rapid = sum(abs(r[1]) for r in rapid) / len(rapid) if rapid else None
        mean_normal = sum(abs(r[1]) for r in normal) / len(normal) if normal else None
        print(f'  day {day}: rapid_max={max_rapid*12:.1f}in  rapid_mean={mean_rapid*12:.1f}in  normal_mean={mean_normal*12:.2f}in')

for blend_low, blend_high in COMBOS:
    run_combo(blend_low, blend_high)
