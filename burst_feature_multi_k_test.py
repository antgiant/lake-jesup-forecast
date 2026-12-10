import backtest_personal2 as b2
from burst_feature_test import fit_ahead_burst, predict_ahead_burst

print(f'{"K":>4}{"days":>6}{"RMSE (no burst)":>18}{"RMSE (+burst)":>16}{"improvement":>13}')
for K in [4, 12, 20, 28, 36, 44, 56]:
    test2022 = [dt for dt in b2.all_dates if dt.year == 2022]
    wek_beta = b2.wekiva_stage1_beta(K, b2.EXCLUDE_2022)
    surge_beta_h = b2.surge_stage1_beta(b2.harney, K, b2.EXCLUDE_2022)
    surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, b2.EXCLUDE_2022)
    beta_h_no = b2.fit_ahead(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h)
    beta_m_no = b2.fit_ahead(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m)
    beta_h_b = fit_ahead_burst(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h)
    beta_m_b = fit_ahead_burst(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m)
    errs_no, errs_b = [], []
    for dt in test2022:
        target_date = (dt + K * b2.STEP).date()
        actual = b2.jesup_daily.get(target_date)
        if actual is None: continue
        h_no = b2.predict_ahead(beta_h_no, b2.harney, dt, K, wek_beta, surge_beta_h)
        m_no = b2.predict_ahead(beta_m_no, b2.monroe, dt, K, wek_beta, surge_beta_m)
        h_b = predict_ahead_burst(beta_h_b, b2.harney, dt, K, wek_beta, surge_beta_h)
        m_b = predict_ahead_burst(beta_m_b, b2.monroe, dt, K, wek_beta, surge_beta_m)
        if h_no is None or m_no is None or h_b is None or m_b is None: continue
        errs_no.append(actual - b2.jesup_translate(h_no, m_no))
        errs_b.append(actual - b2.jesup_translate(h_b, m_b))
    rmse_no = (sum(e*e for e in errs_no)/len(errs_no))**0.5
    rmse_b = (sum(e*e for e in errs_b)/len(errs_b))**0.5
    pct = (rmse_no - rmse_b) / rmse_no * 100
    print(f'{K:>4}{K/4:>6.1f}{rmse_no:>18.3f}{rmse_b:>16.3f}{pct:>12.1f}%')
