"""How much better is Personal 2.0 than simply guessing 'no change' (persistence) or
'current trend continues' (naive linear extrapolation) at each lead time? If the model isn't
beating a naive baseline by much at long lead times, that's a strong, independent signal that
the forecast horizon should be truncated there - not just a 'the RMSE number is big' feeling."""
import backtest_personal2 as b2

test2022 = [dt for dt in b2.all_dates if dt.year == 2022]

print(f'{"K":>4}{"days":>7}{"persistence":>13}{"trend-extrap":>14}{"model":>8}')
for K in [4, 12, 20, 28, 31, 36, 44, 56]:
    wek_beta = b2.wekiva_stage1_beta(K, b2.EXCLUDE_2022)
    surge_beta_h = b2.surge_stage1_beta(b2.harney, K, b2.EXCLUDE_2022)
    surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, b2.EXCLUDE_2022)
    beta_h = b2.fit_ahead(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h)
    beta_m = b2.fit_ahead(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m)

    errs_persist, errs_trend, errs_model = [], [], []
    for dt in test2022:
        target_date = (dt + K * b2.STEP).date()
        actual = b2.jesup_daily.get(target_date)
        if actual is None: continue
        h_now, m_now = b2.harney.get(dt), b2.monroe.get(dt)
        h1, m1 = b2.harney.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP), b2.monroe.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
        if None in (h_now, m_now, h1, m1): continue

        persist = b2.jesup_translate(h_now, m_now)

        days_ahead = K / 4.0
        h_trend = h_now + (h_now - h1) * days_ahead
        m_trend = m_now + (m_now - m1) * days_ahead
        trend_pred = b2.jesup_translate(h_trend, m_trend)

        h = b2.predict_ahead(beta_h, b2.harney, dt, K, wek_beta, surge_beta_h)
        m = b2.predict_ahead(beta_m, b2.monroe, dt, K, wek_beta, surge_beta_m)

        errs_persist.append(actual - persist)
        errs_trend.append(actual - trend_pred)
        if h is not None and m is not None:
            errs_model.append(actual - b2.jesup_translate(h, m))

    rmse_p = (sum(e*e for e in errs_persist)/len(errs_persist))**0.5
    rmse_t = (sum(e*e for e in errs_trend)/len(errs_trend))**0.5
    rmse_m = (sum(e*e for e in errs_model)/len(errs_model))**0.5
    print(f'{K:>4}{K/4:>7.2f}{rmse_p:>13.3f}{rmse_t:>14.3f}{rmse_m:>8.3f}')
