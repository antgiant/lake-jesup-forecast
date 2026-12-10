"""Test decaying the live_bias() correction over the forecast horizon instead of holding it
constant - motivated by check_bias_decay_systematic.py (corr=0.638 between realized error and
how much the bias-at-issue differed from the TRUE bias at target time, across every rapid-rise
sample in 2022). Sweep candidate half-lives (in days) against the FULL standard day-by-day
metrics (not just Ian) to make sure any fix helps broadly rather than just curve-fitting to one
storm."""
import datetime
import backtest_personal2 as bt

STEPS_PER_DAY = 4
CUTOFF_RATE = 0.15
HALF_LIVES_DAYS = [8.0, 16.0, 32.0, 64.0, None]  # None = current behavior (no decay)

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

def run_for_half_life(half_life_days):
    print(f'\n########## half_life={half_life_days} days ##########')
    header_printed = False
    all_results = {}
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
        beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_m_ord, weighted=False)
        beta_m_st = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_m_st, weighted=True)
        betas = (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
                  beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st)

        if half_life_days is None:
            decay = 1.0
        else:
            decay = 0.5 ** ((k / STEPS_PER_DAY) / half_life_days)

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
            pred = bt.jesup_translate(*pred_hm) + bias * decay
            rows.append((actual_target - actual_now, actual_target - pred))

        cutoff = CUTOFF_RATE * day
        rapid = [r for r in rows if abs(r[0]) >= cutoff]
        normal = [r for r in rows if abs(r[0]) < cutoff]
        max_rapid = max(abs(r[1]) for r in rapid) if rapid else None
        mean_rapid = sum(abs(r[1]) for r in rapid) / len(rapid) if rapid else None
        mean_normal = sum(abs(r[1]) for r in normal) / len(normal) if normal else None
        all_results[day] = (max_rapid, mean_rapid, mean_normal)
        if not header_printed:
            print(f'{"day":<5}{"rapid max(in)":>15}{"rapid mean(in)":>16}{"normal mean(in)":>17}')
            header_printed = True
        print(f'{day:<5}{max_rapid*12:>15.1f}{mean_rapid*12:>16.1f}{mean_normal*12:>17.2f}')
    return all_results

all_hl_results = {}
for hl in HALF_LIVES_DAYS:
    all_hl_results[hl] = run_for_half_life(hl)

print('\n\n=== SUMMARY: rapid max (in) by day, across half-life candidates ===')
print(f'{"half_life":<12}' + ''.join(f'day{d:<9}' for d in range(1, 9)))
for hl in HALF_LIVES_DAYS:
    label = 'none' if hl is None else str(hl)
    print(f'{label:<12}' + ''.join(f'{all_hl_results[hl][d][0]*12:<12.1f}' for d in range(1, 9)))

print('\n=== SUMMARY: normal mean (in) by day, across half-life candidates ===')
print(f'{"half_life":<12}' + ''.join(f'day{d:<9}' for d in range(1, 9)))
for hl in HALF_LIVES_DAYS:
    label = 'none' if hl is None else str(hl)
    print(f'{label:<12}' + ''.join(f'{all_hl_results[hl][d][2]*12:<12.2f}' for d in range(1, 9)))
