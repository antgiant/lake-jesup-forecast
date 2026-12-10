"""Idea #3 (rain-volume regime) was rejected as a HARD split because it needs a small, rain-
selected subsample refit that goes unstable at days 5-8 (diagnose_rainvol_blowup.py: k=32 trend
coefficient blew up to -4.70). But the bend itself is real and diverse (confirmed across 10
storms spanning 2008-2026, not Ian in disguise). This tests whether the signal can be captured
WITHOUT a new small-sample fit at all: use rain volume purely as an ADDITIONAL, smooth trigger
on top of the SAME already-fit, full-dataset weighted/unweighted betas the current shipped blend
already uses - blend = max(existing H/M-severity blend, new rain-volume blend). No new model is
fit, so there is no small-sample leverage risk; this only changes WHEN the existing storm-weighted
coefficients get used, not what they are.
"""
import backtest_personal2 as bt

STEPS_PER_DAY = 4
CUTOFF_RATE = 0.15

RAIN_THRESHOLD = {8: 12, 12: 12, 16: 12, 20: 15, 24: 15, 28: 15, 32: 15}
RAMP_WIDTH = 4

def rain_volume(dt, k):
    k_qpf = min(k, bt.QPF_HORIZON_STEPS)
    frb = bt.future_sum(bt.basin, dt, k_qpf)
    frl = bt.future_sum(bt.local, dt, k_qpf)
    if frb is None or frl is None: return None
    return frb + frl

for day in range(2, 9):
    k = day * STEPS_PER_DAY
    threshold = RAIN_THRESHOLD[k]
    wek_beta_ord = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=False)
    wek_beta_st = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=True)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=False)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=True)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=False)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=True)
    beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_h_ord, weighted=False)
    beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_m_ord, weighted=False)
    beta_h_st = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_h_st, weighted=True)
    beta_m_st = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_m_st, weighted=True)

    test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
    rows_current, rows_augmented = [], []
    for dt in test_dates:
        now_date = dt.date()
        target_date = (dt + k * bt.STEP).date()
        actual_now = bt.jesup_daily.get(now_date)
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue

        h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
        m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
        h_st = bt.predict_ahead(beta_h_st, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
        m_st = bt.predict_ahead(beta_m_st, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
        if None in (h_ord, m_ord, h_st, m_st): continue
        realized = actual_target - actual_now

        h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
        severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
        blend_c = 0.0 if severity <= bt.BLEND_LOW else (
            1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))
        h_c = blend_c * h_st + (1 - blend_c) * h_ord
        m_c = blend_c * m_st + (1 - blend_c) * m_ord
        pred_c = bt.jesup_translate(h_c, m_c) + bt.decayed_bias(bias, k)
        rows_current.append((realized, actual_target - pred_c))

        rv = rain_volume(dt, k)
        rv = rv if rv is not None else 0.0
        lo, hi = threshold - RAMP_WIDTH / 2, threshold + RAMP_WIDTH / 2
        blend_r = 0.0 if rv <= lo else (1.0 if rv >= hi else (rv - lo) / (hi - lo))
        blend_aug = max(blend_c, blend_r)
        h_a = blend_aug * h_st + (1 - blend_aug) * h_ord
        m_a = blend_aug * m_st + (1 - blend_aug) * m_ord
        pred_a = bt.jesup_translate(h_a, m_a) + bt.decayed_bias(bias, k)
        rows_augmented.append((realized, actual_target - pred_a))

    cutoff = CUTOFF_RATE * day
    for label, rows in [('CURRENT (H/M severity only)', rows_current), ('AUGMENTED (+rain-volume trigger)', rows_augmented)]:
        rapid = [r for r in rows if abs(r[0]) >= cutoff]
        normal = [r for r in rows if abs(r[0]) < cutoff]
        mx = max(abs(r[1]) for r in rapid)
        mn_r = sum(abs(r[1]) for r in rapid) / len(rapid)
        mn_n = sum(abs(r[1]) for r in normal) / len(normal)
        print(f'day {day} [{label:<32}]: rapid_max={mx*12:>6.1f}in  rapid_mean={mn_r*12:>5.1f}in  normal_mean={mn_n*12:>5.2f}in')
    print()
