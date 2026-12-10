"""Continuous blend v2: severity = max(|unweighted-predicted Harney delta|, |unweighted-predicted
Monroe delta|) instead of the rejected excess-over-threshold ratio. Diagnosed (diagnose_severity_
proxy.py) that this correctly separates Milton/Ian (large, ~2-3.6 ft) from Fay (modest, ~0.9 ft)
and Nicole/Irma (small) - the opposite of what excess_ratio showed, since it reflects the
magnitude-weighting mechanism's own logic (weight by |actual delta|) rather than which arbitrary
threshold signal happened to cross first.
"""
import datetime
import backtest_personal2 as bt

K = bt.K

def unweighted_predict(dt, train_dates, excl):
    wek_beta = bt.wekiva_stage1_beta(K, excl, weighted=False)
    surge_beta_h = bt.surge_stage1_beta(bt.harney, K, excl, weighted=False)
    surge_beta_m = bt.surge_stage1_beta(bt.monroe, K, excl, weighted=False)
    beta_h = bt.fit_ahead(bt.harney, train_dates, K, wek_beta, surge_beta_h, weighted=False)
    beta_m = bt.fit_ahead(bt.monroe, train_dates, K, wek_beta, surge_beta_m, weighted=False)
    h = bt.predict_ahead(beta_h, bt.harney, dt, K, wek_beta, surge_beta_h)
    m = bt.predict_ahead(beta_m, bt.monroe, dt, K, wek_beta, surge_beta_m)
    return h, m, (wek_beta, surge_beta_h, surge_beta_m, beta_h, beta_m)

def weighted_predict(dt, train_dates, excl):
    wek_beta = bt.wekiva_stage1_beta(K, excl, weighted=True)
    surge_beta_h = bt.surge_stage1_beta(bt.harney, K, excl, weighted=True)
    surge_beta_m = bt.surge_stage1_beta(bt.monroe, K, excl, weighted=True)
    beta_h = bt.fit_ahead(bt.harney, train_dates, K, wek_beta, surge_beta_h, weighted=True)
    beta_m = bt.fit_ahead(bt.monroe, train_dates, K, wek_beta, surge_beta_m, weighted=True)
    h = bt.predict_ahead(beta_h, bt.harney, dt, K, wek_beta, surge_beta_h)
    m = bt.predict_ahead(beta_m, bt.monroe, dt, K, wek_beta, surge_beta_m)
    return h, m

def severity(dt, h_ord, m_ord):
    h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
    return max(abs(h_ord - h_now), abs(m_ord - m_now))

def blend_weight(sev, low, high):
    if sev <= low: return 0.0
    if sev >= high: return 1.0
    return (sev - low) / (high - low)

def run(low, high):
    print(f'=== delta-severity blend, low={low}, high={high} ===')
    misses = []
    for date_str, label, win in bt.events:
        peak_date = bt.peak_dates[label]
        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * bt.STEP
        excl = [bt.exclude_window_for(peak_date)]
        train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]
        h_ord, m_ord, _ = unweighted_predict(issue_dt, train_dates, excl)
        if h_ord is None or m_ord is None:
            print(f'  {label}: missing'); continue
        sev = severity(issue_dt, h_ord, m_ord)
        blend = blend_weight(sev, low, high)
        h_st, m_st = weighted_predict(issue_dt, train_dates, excl)
        h = blend * h_st + (1 - blend) * h_ord
        m = blend * m_st + (1 - blend) * m_ord
        pred = bt.jesup_translate(h, m)
        actual = bt.jesup_daily[peak_date]
        misses.append((label, actual - pred))
        print(f'  {label:<10} severity={sev:.2f} blend={blend:.2f} actual={actual:.2f} pred={pred:.2f} miss={actual-pred:+.2f}')
    if misses:
        print(f'  mean|miss| = {sum(abs(m) for _, m in misses)/len(misses):.3f}')
    print()
    return misses

for low, high in [(0.5, 2.0), (0.5, 1.5), (1.0, 2.5), (0.75, 1.75)]:
    run(low, high)
