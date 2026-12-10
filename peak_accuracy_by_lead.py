"""Where do we actually stand on predicting each storm's PEAK from 1-8 days out? Not the bucketed
rapid/normal view used elsewhere - a direct per-storm, per-lead-day table using the CURRENT
SHIPPED model (regime hybrid, bias-decay half_life=8.0, blend=0.1/0.5), matching this project's
own established event-miss convention (backtest_personal2.py's `events`/`peak_dates`), just run
across every lead day instead of only the single K=32 (8-day) lead that file's own __main__
reports.
"""
import datetime
import backtest_personal2 as bt

STEPS_PER_DAY = 4
# backtest_personal2.py now self-extends harney/monroe/jesup_daily from live data_store series -
# no manual patching needed here any more (see data_store.py's "self-extending" bug-fix note).

# Add the current (Nov-Dec 2026) event to the existing named-storm list - it has a well-defined,
# already-receded peak now (9.231 ft on 2026-12-01, confirmed via the 14-day true-peak lookback
# used elsewhere in this project).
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
    m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
    m_st = bt.predict_ahead(beta_m_st, bt.monroe, dt, k, wek_beta_st, surge_beta_m_st)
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
    # Proper per-storm exclusion (matching backtest_personal2.py's own __main__ convention) -
    # NOT the blanket TRAIN_2022_EXCLUDED, which only excludes 2022 and would leave Fay/Irma/
    # Milton's own storm fit on data that includes that very storm (caught live: a first version
    # of this script did exactly that, an in-sample leak for 3 of the 5 historical storms).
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
        beta_m_ord = bt.fit_ahead(bt.monroe, train_dates, k, wek_beta_ord, surge_beta_m_ord, weighted=False)
        beta_m_st = bt.fit_ahead(bt.monroe, train_dates, k, wek_beta_st, surge_beta_m_st, weighted=True)
        betas = (beta_h_ord, beta_h_st, wek_beta_ord, wek_beta_st, surge_beta_h_ord, surge_beta_h_st,
                  beta_m_ord, beta_m_st, surge_beta_m_ord, surge_beta_m_st)

        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - k * bt.STEP
        bias = bt.live_bias(issue_dt)
        pred_hm = predict_hybrid(issue_dt, k, betas)
        if pred_hm is None or bias is None:
            results[label][day] = None
            continue
        pred = bt.jesup_translate(*pred_hm) + bt.decayed_bias(bias, k)
        results[label][day] = actual_peak - pred  # +: underpredicted; -: overpredicted

labels = [label for _, label, _ in EVENTS]
print(f'{"day":<5}' + ''.join(f'{l:>14}' for l in labels))
for day in range(1, 9):
    row = []
    for label in labels:
        v = results[label].get(day)
        row.append(f'{v*12:>+13.1f}in' if v is not None else f'{"n/a":>14}')
    print(f'{day:<5}' + ''.join(row))

print()
print('Actual observed peaks:')
for _, label, _ in EVENTS:
    print(f'  {label}: {bt.jesup_daily[peak_dates[label]]:.3f} ft on {peak_dates[label]}')
