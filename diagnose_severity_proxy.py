"""The rejected continuous-blend used "ratio over whichever threshold fired" as severity - wrong,
since it reflects which raw SIGNAL crossed its line first, not how large the actual change is.
New hypothesis: use the UNWEIGHTED model's OWN predicted magnitude of change (|pred - now|) as
the severity proxy instead - this directly mirrors magnitude_weight()'s own training logic
(samples weighted by |actual delta|), is available without circularity (the unweighted fit is
cheap and unbiased), and should scale with how dramatic the event actually is, not with which
arbitrary threshold happened to trip. Check this differentiates Milton (should be large) from
Fay (should be smaller DESPITE her unusually high trailing-rain totals, which is exactly what
tripped the old excess_ratio metric into treating her as more "severe" than Milton).
"""
import datetime
import backtest_personal2 as bt

K = bt.K
print(f'{"event":<10}{"h_now":>8}{"h_ord":>8}{"dH_ord":>8}{"m_now":>8}{"m_ord":>8}{"dM_ord":>8}{"actual_dH":>11}{"actual_dM":>11}')
for date_str, label, win in bt.events:
    peak_date = bt.peak_dates[label]
    issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * bt.STEP
    excl = [bt.exclude_window_for(peak_date)]
    train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

    wek_beta = bt.wekiva_stage1_beta(K, excl, weighted=False)
    surge_beta_h = bt.surge_stage1_beta(bt.harney, K, excl, weighted=False)
    surge_beta_m = bt.surge_stage1_beta(bt.monroe, K, excl, weighted=False)
    beta_h = bt.fit_ahead(bt.harney, train_dates, K, wek_beta, surge_beta_h, weighted=False)
    beta_m = bt.fit_ahead(bt.monroe, train_dates, K, wek_beta, surge_beta_m, weighted=False)
    h_now, m_now = bt.harney.get(issue_dt), bt.monroe.get(issue_dt)
    h_ord = bt.predict_ahead(beta_h, bt.harney, issue_dt, K, wek_beta, surge_beta_h)
    m_ord = bt.predict_ahead(beta_m, bt.monroe, issue_dt, K, wek_beta, surge_beta_m)
    target_dt = issue_dt + K * bt.STEP
    h_actual, m_actual = bt.harney.get(target_dt), bt.monroe.get(target_dt)
    dH_actual = (h_actual - h_now) if h_actual is not None else None
    dM_actual = (m_actual - m_now) if m_actual is not None else None
    print(f'{label:<10}{h_now:>8.2f}{h_ord:>8.2f}{h_ord-h_now:>8.2f}{m_now:>8.2f}{m_ord:>8.2f}{m_ord-m_now:>8.2f}'
          f'{dH_actual:>11.2f}{dM_actual:>11.2f}' if dH_actual is not None and dM_actual is not None
          else f'{label}: actual target data missing')
