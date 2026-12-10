"""Why is the 2026 event's undershoot so much worse than everything else, especially the jump
from day5 (+3.1in) to day6 (+7.3in)? Break down h_ord/h_st/blend/bias at each issue time to see
exactly where the miss comes from.
"""
import datetime
import backtest_personal2 as bt

peak_date = datetime.date(2026, 11, 30)
actual_peak = bt.jesup_daily[peak_date]
excl = [bt.exclude_window_for(peak_date)]
train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

for day in range(1, 9):
    k = day * 4
    wek_beta_ord = bt.wekiva_stage1_beta(k, excl, weighted=False)
    wek_beta_st = bt.wekiva_stage1_beta(k, excl, weighted=True)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, k, excl, weighted=False)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, k, excl, weighted=True)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, k, excl, weighted=False)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, k, excl, weighted=True)
    beta_h_ord = bt.fit_ahead(bt.harney, train_dates, k, wek_beta_ord, surge_beta_h_ord, weighted=False)
    beta_h_st = bt.fit_ahead(bt.harney, train_dates, k, wek_beta_st, surge_beta_h_st, weighted=True)
    beta_m_ord = bt.fit_ahead(bt.monroe, train_dates, k, wek_beta_ord, surge_beta_m_ord, weighted=False)
    beta_m_st = bt.fit_ahead(bt.monroe, train_dates, k, wek_beta_st, surge_beta_m_st, weighted=True)

    issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - k * bt.STEP
    h_now, m_now = bt.harney.get(issue_dt), bt.monroe.get(issue_dt)
    h_ord = bt.predict_ahead(beta_h_ord, bt.harney, issue_dt, k, wek_beta_ord, surge_beta_h_ord)
    h_st = bt.predict_ahead(beta_h_st, bt.harney, issue_dt, k, wek_beta_st, surge_beta_h_st)
    m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, issue_dt, k, wek_beta_ord, surge_beta_m_ord)
    m_st = bt.predict_ahead(beta_m_st, bt.monroe, issue_dt, k, wek_beta_st, surge_beta_m_st)

    h_actual = bt.harney.get(issue_dt + k * bt.STEP)
    m_actual = bt.monroe.get(issue_dt + k * bt.STEP)

    if k <= bt.DAY1_STEPS:
        blend = 1.0 if bt.is_storm_regime(issue_dt) else 0.0
    else:
        severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
        blend = 0.0 if severity <= bt.BLEND_LOW else (
            1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))

    h_blend = blend * h_st + (1 - blend) * h_ord
    m_blend = blend * m_st + (1 - blend) * m_ord
    bias = bt.live_bias(issue_dt)
    pred = bt.jesup_translate(h_blend, m_blend) + bt.decayed_bias(bias, k)

    print(f'day {day} (issue {issue_dt.date()}):')
    print(f'  harney: now={h_now:.2f} ord_pred={h_ord:.2f} st_pred={h_st:.2f} ACTUAL={h_actual}')
    print(f'  monroe: now={m_now:.2f} ord_pred={m_ord:.2f} st_pred={m_st:.2f} ACTUAL={m_actual}')
    print(f'  blend={blend:.3f}  bias={bias:+.3f}  jesup_pred={pred:.3f}  actual_peak={actual_peak:.3f}  err={(actual_peak-pred)*12:+.1f}in')
    print()
