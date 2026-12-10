"""Does weighted least squares still earn its keep WITHIN the horizon we actually use now
(1-32 steps / 8 days), or was its validated benefit concentrated in the 33-56 step tail that's
since been truncated away? Tests both weighted (current default) and unweighted (monkey-patched
magnitude_weight -> always 1.0, degenerating fit_ols to plain OLS) across several k within
1-32, using the same full-window storm test and general-2022 RMSE test used throughout this
project - not just at one k, across the whole range we now ship."""
import backtest_personal2 as b2

def run_suite(label, weighted):
    if weighted:
        b2.magnitude_weight = lambda delta: max(0.1, abs(delta))
    else:
        b2.magnitude_weight = lambda delta: 1.0

    print(f'\n=== {label} ===')
    print(f'{"K":>4}{"days":>7}{"general RMSE":>14}')
    test2022 = [dt for dt in b2.all_dates if dt.year == 2022]
    for K in [8, 16, 24, 32]:
        wek_beta = b2.wekiva_stage1_beta(K, b2.EXCLUDE_2022)
        surge_beta_h = b2.surge_stage1_beta(b2.harney, K, b2.EXCLUDE_2022)
        surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, b2.EXCLUDE_2022)
        beta_h = b2.fit_ahead(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h)
        beta_m = b2.fit_ahead(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m)
        errs = []
        for dt in test2022:
            target_date = (dt + K * b2.STEP).date()
            actual = b2.jesup_daily.get(target_date)
            if actual is None: continue
            h = b2.predict_ahead(beta_h, b2.harney, dt, K, wek_beta, surge_beta_h)
            m = b2.predict_ahead(beta_m, b2.monroe, dt, K, wek_beta, surge_beta_m)
            if h is None or m is None: continue
            errs.append(actual - b2.jesup_translate(h, m))
        rmse = (sum(e*e for e in errs)/len(errs))**0.5
        print(f'{K:>4}{K/4:>7.2f}{rmse:>14.4f}')

    # full-window storm test at K=32 (the new standard)
    K = 32
    all_miss = []
    for date_str, label2, win in b2.events:
        peak_date = b2.peak_dates[label2]
        excl = [b2.exclude_window_for(peak_date)]
        train_dates = [dt for dt in b2.all_dates if not (excl[0][0] <= dt <= excl[0][1])]
        wek_beta = b2.wekiva_stage1_beta(K, excl)
        surge_beta_h = b2.surge_stage1_beta(b2.harney, K, excl)
        surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, excl)
        beta_h = b2.fit_ahead(b2.harney, train_dates, K, wek_beta, surge_beta_h)
        beta_m = b2.fit_ahead(b2.monroe, train_dates, K, wek_beta, surge_beta_m)
        window_dates = [dt for dt in b2.all_dates if abs((dt.date() - peak_date).days) <= win]
        for dt in window_dates:
            target_date = (dt + K * b2.STEP).date()
            actual = b2.jesup_daily.get(target_date)
            if actual is None: continue
            h = b2.predict_ahead(beta_h, b2.harney, dt, K, wek_beta, surge_beta_h)
            m = b2.predict_ahead(beta_m, b2.monroe, dt, K, wek_beta, surge_beta_m)
            if h is None or m is None: continue
            all_miss.append(actual - b2.jesup_translate(h, m))
    ma = sum(abs(x) for x in all_miss) / len(all_miss)
    print(f'full-window storm mean|miss| at K=32 (8 days), n={len(all_miss)}: {ma:.4f}')

run_suite('WEIGHTED (current default)', weighted=True)
run_suite('UNWEIGHTED (plain OLS)', weighted=False)
