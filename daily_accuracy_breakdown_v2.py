"""v2: redo the 1-day rapid-rise/normal breakdown WITH the live bias anchor applied - predict_
jesup_personal2.py's personal2_forecast() computes bias = actual_jesup_now - jesup_translate(
harney_now, monroe_now) and adds it to every forecast; backtest_personal2.py's validation never
did this. check_translate_same_day_bias.py confirmed a persistent +1.06 in same-day bias in the
raw translate formula across 18 years - this should explain most of v1's inflated "normal" error.
"""
import datetime
import backtest_personal2 as bt

K = 4

wek_beta_ord = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=False)
wek_beta_st = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=True)
surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=False)
surge_beta_h_st = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=True)
surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=False)
surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=True)
beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_h_ord, weighted=False)
beta_h_st = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_h_st, weighted=True)
beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_m_ord, weighted=False)
beta_m_st = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_m_st, weighted=True)

test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
rows = []
for dt in test_dates:
    now_date = dt.date()
    target_date = (dt + K * bt.STEP).date()
    actual_now = bt.jesup_daily.get(now_date)
    actual_target = bt.jesup_daily.get(target_date)
    if actual_now is None or actual_target is None: continue
    h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
    if h_now is None or m_now is None: continue
    bias = actual_now - bt.jesup_translate(h_now, m_now)  # the live anchor, computed exactly
                                                            # as personal2_forecast() does it
    storm = bt.is_storm_regime(dt)
    if storm:
        h = bt.predict_ahead(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
        m = bt.predict_ahead(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)
    else:
        h = bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
        m = bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
    if h is None or m is None: continue
    pred = bt.jesup_translate(h, m) + bias
    realized_change = actual_target - actual_now
    error = actual_target - pred
    rows.append((dt, realized_change, error, storm))

print(f'n={len(rows)} samples (2022, K=4 steps = 1 day), WITH live bias anchor applied')
cutoff = 0.15
rapid = [r for r in rows if abs(r[1]) >= cutoff]
normal = [r for r in rows if abs(r[1]) < cutoff]
max_err_rapid = max(abs(r[2]) for r in rapid)
mean_err_rapid = sum(abs(r[2]) for r in rapid) / len(rapid)
mean_err_normal = sum(abs(r[2]) for r in normal) / len(normal)
mean_signed_normal = sum(r[2] for r in normal) / len(normal)
print(f'RAPID (n={len(rapid)}):  max|error|={max_err_rapid:.3f} ft ({max_err_rapid*12:.1f} in)  '
      f'mean|error|={mean_err_rapid:.3f} ft ({mean_err_rapid*12:.1f} in)')
print(f'NORMAL (n={len(normal)}): mean|error|={mean_err_normal:.4f} ft ({mean_err_normal*12:.2f} in)  '
      f'mean SIGNED={mean_signed_normal*12:+.2f} in')

print('\nWorst 10 overall:')
worst = sorted(rows, key=lambda r: -abs(r[2]))[:10]
for dt, chg, err, storm in worst:
    print(f'  {dt}  realized_change={chg:+.2f}  error={err:+.3f} ft ({err*12:+.1f} in)  regime={"STORM" if storm else "ordinary"}')
