"""Same per-storm, per-lead-day peak table as peak_accuracy_by_lead.py, but with the extended
Monroe model (+ Harney level/trend at issue time) instead of the standard one - to see directly
whether this closes the 2026 event's diagnosed gap and whether it regresses any other storm.
"""
import datetime
import backtest_personal2 as bt
import test_monroe_harney_feature as mh

STEPS_PER_DAY = 4

EVENTS = list(bt.events) + [('2026-12-01', '2026 event', 10)]
peak_dates = {}
for date_str, label, win in EVENTS:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in bt.jesup_daily if abs((d - anchor).days) <= win]
    peak_dates[label] = max(window, key=lambda d: bt.jesup_daily[d])

def predict_hybrid(dt, k, betas):
    (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
     beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st) = betas
    h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
    h_st = bt.predict_ahead(beta_h_st, bt.harney, dt, k, wek_beta_st, surge_beta_h_st)
    m_ord = mh.predict_monroe_ext(beta_m_ord, dt, k, wek_beta_ord, surge_beta_m_ord)
    m_st = mh.predict_monroe_ext(beta_m_st, dt, k, wek_beta_st, surge_beta_m_st)
    if None in (h_ord, h_st, m_ord, m_st): return None
    if k <= bt.DAY1_STEPS:
        blend = 1.0 if bt.is_storm_regime(dt) else 0.0
    else:
        h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
        severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
        blend = 0.0 if severity <= bt.BLEND_LOW else (
            1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return h, m

results = {label: {} for _, label, _ in EVENTS}
for date_str, label, win in EVENTS:
    peak_date = peak_dates[label]
    actual_peak = bt.jesup_daily[peak_date]
    excl = [bt.exclude_window_for(peak_date)]
    train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

    for day in range(1, 9):
        k = day * STEPS_PER_DAY
        wek_beta_ord = bt.wekiva_stage1_beta(k, excl, weighted=False)
        wek_beta_st = bt.wekiva_stage1_beta(k, excl, weighted=True)
        surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, k, excl, weighted=False)
        surge_beta_h_st = bt.surge_stage1_beta(bt.harney, k, excl, weighted=True)
        surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, k, excl, weighted=False)
        surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, k, excl, weighted=True)
        beta_h_ord = bt.fit_ahead(bt.harney, train_dates, k, wek_beta_ord, surge_beta_h_ord, weighted=False)
        beta_h_st = bt.fit_ahead(bt.harney, train_dates, k, wek_beta_st, surge_beta_h_st, weighted=True)
        beta_m_ord = mh.fit_monroe_ext(train_dates, k, wek_beta_ord, surge_beta_m_ord, weighted=False)
        beta_m_st = mh.fit_monroe_ext(train_dates, k, wek_beta_st, surge_beta_m_st, weighted=True)
        betas = (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
                  beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st)

        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - k * bt.STEP
        bias = bt.live_bias(issue_dt)
        pred_hm = predict_hybrid(issue_dt, k, betas)
        if pred_hm is None or bias is None:
            results[label][day] = None
            continue
        pred = bt.jesup_translate(*pred_hm) + bt.decayed_bias(bias, k)
        results[label][day] = actual_peak - pred

labels = [label for _, label, _ in EVENTS]
print(f'{"day":<5}' + ''.join(f'{l:>14}' for l in labels))
for day in range(1, 9):
    row = []
    for label in labels:
        v = results[label].get(day)
        row.append(f'{v*12:>+13.1f}in' if v is not None else f'{"n/a":>14}')
    print(f'{day:<5}' + ''.join(row))
