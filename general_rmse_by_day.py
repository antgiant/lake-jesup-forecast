"""General (2022-held-out) RMSE by day-out, 1-8 days, both regime-hybrid (current production) and
the severity-blend candidate, bias anchor applied throughout - the other half of a complete
day-by-day report alongside severity_blend_full_window.py's per-event table.
"""
import datetime
import backtest_personal2 as bt

DAYS = list(range(1, 9))
STEPS_PER_DAY = 4
LOW, HIGH = 1.0, 2.5

def severity_blend_predict(dt, k, betas):
    (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
     beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st) = betas
    h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
    h_st = bt.predict_ahead(beta_h_st, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
    m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
    m_st = bt.predict_ahead(beta_m_st, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
    if None in (h_ord, h_st, m_ord, m_st): return None
    h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
    severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
    blend = 0.0 if severity <= LOW else (1.0 if severity >= HIGH else (severity - LOW) / (HIGH - LOW))
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return h, m

def regime_hybrid_predict_bias(dt, k, betas):
    (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
     beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st) = betas
    storm = bt.is_storm_regime(dt)
    if storm:
        h = bt.predict_ahead(beta_h_st, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
        m = bt.predict_ahead(beta_m_st, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
    else:
        h = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
        m = bt.predict_ahead(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
    if h is None or m is None: return None
    return h, m

test2022 = [dt for dt in bt.all_dates if dt.year == 2022]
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

    errs_rh, errs_sb = [], []
    for dt in test2022:
        target_date = (dt + k * bt.STEP).date()
        actual = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual is None or bias is None: continue
        rh = regime_hybrid_predict_bias(dt, k, betas)
        sb = severity_blend_predict(dt, k, betas)
        if rh: errs_rh.append(actual - (bt.jesup_translate(*rh) + bias))
        if sb: errs_sb.append(actual - (bt.jesup_translate(*sb) + bias))
    rmse_rh = (sum(e*e for e in errs_rh)/len(errs_rh))**0.5 if errs_rh else None
    rmse_sb = (sum(e*e for e in errs_sb)/len(errs_sb))**0.5 if errs_sb else None
    results[day] = (rmse_rh, rmse_sb, len(errs_rh))
    print(f'day {day} done: regime-hybrid RMSE={rmse_rh:.3f}  severity-blend RMSE={rmse_sb:.3f}  n={len(errs_rh)}', flush=True)

print('\n=== TABLE: general 2022 RMSE (ft) by day-out ===')
print(f'{"day":<5}{"regime-hybrid":>15}{"severity-blend":>16}')
for day in DAYS:
    rh, sb, n = results[day]
    print(f'{day:<5}{rh:>15.3f}{sb:>16.3f}')
