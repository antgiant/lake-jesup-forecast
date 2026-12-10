"""Check whether the 20.7-inch max error is one rare outlier (Ian's very first onset snapshot,
essentially unprecedented in the training record) vs a systematic problem across the 66 rapid-
rise samples - matters for deciding whether more feature engineering can realistically help, or
whether this is an out-of-training-distribution extrapolation limit worth accepting/flagging
rather than chasing further.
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
    storm = bt.is_storm_regime(dt)
    if storm:
        h = bt.predict_ahead(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
        m = bt.predict_ahead(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)
    else:
        h = bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
        m = bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
    if h is None or m is None: continue
    pred = bt.jesup_translate(h, m)
    rows.append((dt, actual_target - actual_now, actual_target - pred, storm))

cutoff = 0.15
rapid = [r for r in rows if abs(r[1]) >= cutoff]
rapid.sort(key=lambda r: -abs(r[2]))
print(f'All {len(rapid)} RAPID-RISE samples (|realized change| >= {cutoff} ft/day), worst first:')
for dt, chg, err, storm in rapid:
    print(f'  {dt}  realized_change={chg:+.2f}  error={err:+.3f} ft ({err*12:+.1f} in)  regime={"STORM" if storm else "ordinary"}')

errs_sorted = sorted(abs(r[2]) for r in rapid)
print(f'\nRapid-bucket |error| distribution: median={errs_sorted[len(errs_sorted)//2]*12:.1f} in  '
      f'p75={errs_sorted[int(len(errs_sorted)*0.75)]*12:.1f} in  max={errs_sorted[-1]*12:.1f} in')
excl_sept2829 = [r for r in rapid if not (r[0].date() in (datetime.date(2022,9,28), datetime.date(2022,9,29)))]
if excl_sept2829:
    print(f'\nExcluding the Sept 28-29 Ian-onset cluster entirely ({len(rapid)-len(excl_sept2829)} samples removed):')
    print(f'  max|error| of remaining {len(excl_sept2829)} rapid samples = {max(abs(r[2]) for r in excl_sept2829)*12:.1f} in')
