"""Systematic check: across every rapid-rise sample at days 2/4/6/8 (2022, the Ian window and
beyond), does the gap between live_bias(issue_time) and the TRUE bias at target time (computed
from actual future Harney/Monroe/Jesup) correlate with the actual prediction error? If bias decay
explains most of the overshoot, (true_bias_at_target - bias_at_issue) should track closely with
the realized error."""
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

all_rows = []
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
    for dt in test_dates:
        target_dt = dt + k * bt.STEP
        now_date, target_date = dt.date(), target_dt.date()
        actual_now = bt.jesup_daily.get(now_date)
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue
        realized = actual_target - actual_now
        if abs(realized) < cutoff: continue
        pred_hm = predict_hybrid(dt, k, betas)
        if pred_hm is None: continue
        pred = bt.jesup_translate(*pred_hm) + bias
        err = actual_target - pred

        h_target, m_target = bt.harney.get(target_dt), bt.monroe.get(target_dt)
        if h_target is None or m_target is None:
            continue
        true_bias_target = actual_target - bt.jesup_translate(h_target, m_target)
        bias_decay = true_bias_target - bias  # how much the bias correction OVER/UNDER-shot
        all_rows.append((day, dt, err, bias, true_bias_target, bias_decay))

# Correlation between bias_decay and err
import math
n = len(all_rows)
mean_x = sum(r[5] for r in all_rows) / n
mean_y = sum(r[2] for r in all_rows) / n
cov = sum((r[5]-mean_x)*(r[2]-mean_y) for r in all_rows) / n
var_x = sum((r[5]-mean_x)**2 for r in all_rows) / n
var_y = sum((r[2]-mean_y)**2 for r in all_rows) / n
corr = cov / math.sqrt(var_x*var_y) if var_x > 0 and var_y > 0 else float('nan')
print(f'n={n} rapid-rise samples with future H/M actuals available')
print(f'correlation(bias_decay, realized_error) = {corr:.3f}')
print(f'(bias_decay = true_bias_at_target - bias_used_at_issue; if this tracks the error,')
print(f' projecting a stale bias forward is the dominant mechanism)')
print()

all_rows.sort(key=lambda r: -abs(r[2]))
print(f'{"day":<5}{"issue_dt":<22}{"error(in)":>11}{"bias_used":>11}{"true_bias@tgt":>15}{"bias_decay(in)":>16}')
for day, dt, err, bias, true_bias, decay in all_rows[:25]:
    print(f'{day:<5}{str(dt):<22}{err*12:>+11.1f}{bias:>+11.3f}{true_bias:>+15.3f}{decay*12:>+16.1f}')
