"""Validate weighted least squares + the smoothed/ramped surge fix (both now defaults in
backtest_personal2.py) against the robust full-storm-window test: every 6-hourly forecast made
during each storm's own window, not just one cherry-picked point.
Baseline numbers for comparison:
  original unweighted model:              mean|miss| 0.256 ft, general RMSE 0.347 ft
  + weighted least squares:               mean|miss| 0.231 ft, general RMSE 0.305 ft
  + smoothed/ramped surge (no bump):      mean|miss| 0.233 ft, general RMSE 0.304 ft  (current)
Discharge was also tried as a feature here and rejected - see AGENTS.md / discharge_multi_k_test.py.
"""
import datetime
import backtest_personal2 as b2

STEP = b2.STEP
K = b2.K

print(f'{"event":<10}{"n":>5}{"mean|miss|":>12}')
all_miss = []
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    excl = [b2.exclude_window_for(peak_date)]
    train_dates = [dt for dt in b2.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

    wek_beta = b2.wekiva_stage1_beta(K, excl)
    surge_beta_h = b2.surge_stage1_beta(b2.harney, K, excl)
    surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, excl)
    beta_h = b2.fit_ahead(b2.harney, train_dates, K, wek_beta, surge_beta_h)
    beta_m = b2.fit_ahead(b2.monroe, train_dates, K, wek_beta, surge_beta_m)

    window_dates = [dt for dt in b2.all_dates if abs((dt.date() - peak_date).days) <= win]
    misses = []
    for dt in window_dates:
        target_date = (dt + K * STEP).date()
        actual = b2.jesup_daily.get(target_date)
        if actual is None: continue
        h = b2.predict_ahead(beta_h, b2.harney, dt, K, wek_beta, surge_beta_h)
        m = b2.predict_ahead(beta_m, b2.monroe, dt, K, wek_beta, surge_beta_m)
        if h is None or m is None: continue
        pred = b2.jesup_translate(h, m)
        misses.append(actual - pred)
    if not misses:
        print(f'{label:<10} no data'); continue
    ma = sum(abs(x) for x in misses) / len(misses)
    all_miss.extend(misses)
    print(f'{label:<10}{len(misses):>5}{ma:>12.3f}')

print(f'\nacross all 5 storm windows combined (n={len(all_miss)}):')
print(f'  mean|miss| = {sum(abs(x) for x in all_miss)/len(all_miss):.3f}')

print('\n--- general accuracy (2022 held out) ---')
test2022 = [dt for dt in b2.all_dates if dt.year == 2022]
wek_beta = b2.wekiva_stage1_beta(K, b2.EXCLUDE_2022)
surge_beta_h = b2.surge_stage1_beta(b2.harney, K, b2.EXCLUDE_2022)
surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, b2.EXCLUDE_2022)
beta_h = b2.fit_ahead(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h)
beta_m = b2.fit_ahead(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m)
errs = []
for dt in test2022:
    target_date = (dt + K * STEP).date()
    actual = b2.jesup_daily.get(target_date)
    if actual is None: continue
    h = b2.predict_ahead(beta_h, b2.harney, dt, K, wek_beta, surge_beta_h)
    m = b2.predict_ahead(beta_m, b2.monroe, dt, K, wek_beta, surge_beta_m)
    if h is None or m is None: continue
    errs.append(actual - b2.jesup_translate(h, m))
rmse = (sum(e*e for e in errs)/len(errs))**0.5
print(f'general 2022 RMSE = {rmse:.3f}  n={len(errs)}')
