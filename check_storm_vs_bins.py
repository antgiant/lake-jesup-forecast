"""Where does each named storm's own percent error fall relative to its size bucket's spread
(the IQR whiskers in 'How Much, How Wrong')? Answers: is the -31% median offset something every
individual storm sits near, or is it a bulk/ordinary-day property that storms scatter around?"""
import datetime, json
import backtest_personal2 as b2

STEP = b2.STEP
K = b2.K
bins_summary = json.load(open('height_delta_grading.json'))['binned_summary']

def bin_for(abs_delta):
    for b in bins_summary:
        if b['lo'] <= abs_delta < b['hi']:
            return b
    return bins_summary[-1]

print(f'{"event":<10}{"actual_d":>9}{"pred_d":>9}{"pct_err":>9}{"bin":>12}{"bin_median":>11}{"bin_p25":>9}{"bin_p75":>9}')
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * STEP
    excl = [b2.exclude_window_for(peak_date)]
    train_dates = [dt for dt in b2.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

    wek_beta = b2.wekiva_stage1_beta(K, excl)
    surge_beta_h = b2.surge_stage1_beta(b2.harney, K, excl)
    surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, excl)
    beta_h = b2.fit_ahead(b2.harney, train_dates, K, wek_beta, surge_beta_h)
    beta_m = b2.fit_ahead(b2.monroe, train_dates, K, wek_beta, surge_beta_m)

    h_now, m_now = b2.harney.get(issue_dt), b2.monroe.get(issue_dt)
    target_dt = issue_dt + K * STEP
    h_act, m_act = b2.harney.get(target_dt), b2.monroe.get(target_dt)
    h_pred = b2.predict_ahead(beta_h, b2.harney, issue_dt, K, wek_beta, surge_beta_h)
    m_pred = b2.predict_ahead(beta_m, b2.monroe, issue_dt, K, wek_beta, surge_beta_m)
    if None in (h_now, m_now, h_act, m_act, h_pred, m_pred):
        print(f'{label:<10} missing data'); continue

    issue_j = b2.jesup_translate(h_now, m_now)
    actual_delta = b2.jesup_translate(h_act, m_act) - issue_j
    pred_delta = b2.jesup_translate(h_pred, m_pred) - issue_j
    pct_err = (pred_delta - actual_delta) / actual_delta * 100 if abs(actual_delta) >= 0.03 else float('nan')
    b = bin_for(abs(actual_delta))
    print(f'{label:<10}{actual_delta:>9.2f}{pred_delta:>9.2f}{pct_err:>+9.1f}{b["bin"]:>12}{b["median"]:>+11.1f}{b["p25"]:>+9.1f}{b["p75"]:>+9.1f}')
