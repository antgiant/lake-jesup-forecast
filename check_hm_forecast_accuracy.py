"""Check hypothesis: is Monroe's own k-day-ahead forecast noisier than Harney's? If so, that
would explain why the new translate formula (heavier Monroe weight, 0.856 vs 0.642) hurts
end-to-end accuracy despite being a better fit for TRUE same-day values.
"""
import backtest_personal2 as bt

for day in (1, 4, 8):
    k = day * 4
    wek_beta_ord = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=False)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=False)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=False)
    beta_h = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_h_ord, weighted=False)
    beta_m = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_m_ord, weighted=False)

    h_errs, m_errs = [], []
    for dt in bt.all_dates:
        if dt.year != 2022: continue
        h_pred = bt.predict_ahead(beta_h, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
        m_pred = bt.predict_ahead(beta_m, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
        h_actual = bt.harney.get(dt + k * bt.STEP)
        m_actual = bt.monroe.get(dt + k * bt.STEP)
        if h_pred is not None and h_actual is not None: h_errs.append(h_actual - h_pred)
        if m_pred is not None and m_actual is not None: m_errs.append(m_actual - m_pred)

    h_rmse = (sum(e*e for e in h_errs)/len(h_errs))**0.5
    m_rmse = (sum(e*e for e in m_errs)/len(m_errs))**0.5
    h_mean = sum(abs(e) for e in h_errs)/len(h_errs)
    m_mean = sum(abs(e) for e in m_errs)/len(m_errs)
    print(f'day {day}: Harney RMSE={h_rmse:.3f}ft mean|err|={h_mean:.3f}ft (n={len(h_errs)})   '
          f'Monroe RMSE={m_rmse:.3f}ft mean|err|={m_mean:.3f}ft (n={len(m_errs)})')
