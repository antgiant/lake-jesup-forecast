"""
Re-test the fudge factor against each named storm's WHOLE window (every 6-hourly issue time in
the +/-10 day, or +/-4 day for Nicole, window used to define that storm's exclusion zone), not
just the single issue time whose 9-day-ahead target happens to land exactly on the historically-
recorded peak date. That single-point convention (inherited from backtest_personal2.py's own
__main__ block) is what every "5 storms" check in this project has used so far - it's just one
data point per storm, and the episode-independence check just showed real moment-to-moment
variance even within one storm's own window, so a single point may not represent how the fudge
factor affects that storm's forecasts as a whole.
"""
import datetime, statistics
import backtest_personal2 as b2
import fudge_factor_test as ft

STEP = b2.STEP
K = b2.K

print(f'{"event":<10}{"n":>5}{"mean|miss| raw":>16}{"mean|miss| fudged":>19}{"fudge":>8}')
all_raw, all_fudged = [], []
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    excl = [b2.exclude_window_for(peak_date)]
    train_dates = [dt for dt in b2.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

    wek_beta = b2.wekiva_stage1_beta(K, excl)
    surge_beta_h = b2.surge_stage1_beta(b2.harney, K, excl)
    surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, excl)
    beta_h = b2.fit_ahead(b2.harney, train_dates, K, wek_beta, surge_beta_h)
    beta_m = b2.fit_ahead(b2.monroe, train_dates, K, wek_beta, surge_beta_m)
    train_rows = ft.collect_deltas(train_dates, K, wek_beta, surge_beta_h, surge_beta_m, beta_h, beta_m)
    fudge = ft.fit_fudge_median_ratio(train_rows)

    window_dates = [dt for dt in b2.all_dates
                     if abs((dt.date() - peak_date).days) <= win]
    raw_misses, fudged_misses = [], []
    for dt in window_dates:
        target_date = (dt + K * STEP).date()
        actual = b2.jesup_daily.get(target_date)
        h_now, m_now = b2.harney.get(dt), b2.monroe.get(dt)
        if actual is None or h_now is None or m_now is None: continue
        h = b2.predict_ahead(beta_h, b2.harney, dt, K, wek_beta, surge_beta_h)
        m = b2.predict_ahead(beta_m, b2.monroe, dt, K, wek_beta, surge_beta_m)
        if h is None or m is None: continue
        pred = b2.jesup_translate(h, m)
        pred_fudged = ft.predict_corrected(h_now, m_now, h, m, fudge)
        raw_misses.append(actual - pred)
        fudged_misses.append(actual - pred_fudged)
    if not raw_misses:
        print(f'{label:<10} no data in window'); continue
    mr = sum(abs(x) for x in raw_misses) / len(raw_misses)
    mf = sum(abs(x) for x in fudged_misses) / len(fudged_misses)
    all_raw.extend(raw_misses); all_fudged.extend(fudged_misses)
    print(f'{label:<10}{len(raw_misses):>5}{mr:>16.3f}{mf:>19.3f}{fudge:>8.2f}')

print(f'\nacross all 5 storm windows combined (n={len(all_raw)}):')
print(f'  mean|miss| raw    = {sum(abs(x) for x in all_raw)/len(all_raw):.3f}')
print(f'  mean|miss| fudged = {sum(abs(x) for x in all_fudged)/len(all_fudged):.3f}')
