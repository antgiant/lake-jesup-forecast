"""Does elevated trailing-30-day rain precede a large Personal 2.0 forecast error across the
OTHER named historical storms too, not just the 2026 event the binned diagnostic was built on?
The binned check in build_error_predictor.py found a clean out-of-sample pattern for 2026
(mean|error| roughly tripling from the lowest to highest trail_rain30 quartile) but only a weak,
non-monotonic one in the full historical TRAIN set - a single n=200 event showing a strong pattern
while the full n=4036 record doesn't is exactly the kind of thing that could be a fluke, not a real
generalizable signal. Checking it against Fay/Irma/Ian/Nicole/Milton directly, the same way this
project checks every other candidate signal against its own established named-storm set rather
than trusting one event alone.
"""
import datetime
import backtest_personal2 as bt
from baked_personal2_coefficients import (
    WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM,
    WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY,
)

DAY1_STEPS = 4
BLEND_LOW, BLEND_HIGH = 0.1, 0.5
BIAS_HALF_LIFE_DAYS = 8.0
K = 32  # 8 days - the horizon with the clearest 2026 signal

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def p2_predict_at(issue_dt, k):
    storm = bt.is_storm_regime(issue_dt)
    bias = bt.live_bias(issue_dt)
    if bias is None:
        return None
    h_ord = bt.predict_ahead(HARNEY_BETA_ORDINARY[k], bt.harney, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_H_ORDINARY[k])
    h_st = bt.predict_ahead(HARNEY_BETA_STORM[k], bt.harney, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_H_STORM[k])
    m_ord = bt.predict_ahead(MONROE_BETA_ORDINARY[k], bt.monroe, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_M_ORDINARY[k])
    m_st = bt.predict_ahead(MONROE_BETA_STORM[k], bt.monroe, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_M_STORM[k])
    if None in (h_ord, h_st, m_ord, m_st):
        return None
    if k <= DAY1_STEPS:
        blend = 1.0 if storm else 0.0
    else:
        h_now, m_now = bt.harney.get(issue_dt), bt.monroe.get(issue_dt)
        severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
        blend = 0.0 if severity <= BLEND_LOW else (
            1.0 if severity >= BLEND_HIGH else (severity - BLEND_LOW) / (BLEND_HIGH - BLEND_LOW))
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return bt.jesup_translate(h, m) + decayed_bias(bias, k)

TRAIL_RAIN30_P75 = 11.56  # from build_error_predictor.py's TRAIN-derived quartile edges

print(f'{"storm":<10}{"issue date":<12}{"trail_rain30":>14}{"|error|(in)":>14}')
for date_str, label, win in bt.events:
    peak_date = bt.peak_dates[label]
    for days_before in (10, 7, 5, 3):
        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - datetime.timedelta(days=days_before)
        issue_dt = min(bt.harney, key=lambda x: abs((x - issue_dt).total_seconds()))
        pred = p2_predict_at(issue_dt, K)
        if pred is None:
            continue
        target_date = (issue_dt + K * bt.STEP).date()
        actual = bt.jesup_daily.get(target_date)
        if actual is None:
            continue
        tr30 = (bt.trailing_sum(bt.basin, issue_dt, steps=120) or 0.0) + (bt.trailing_sum(bt.local, issue_dt, steps=120) or 0.0)
        err_in = abs(actual - pred) * 12
        flag = ' <-- TOP QUARTILE' if tr30 > TRAIL_RAIN30_P75 else ''
        print(f'{label:<10}{issue_dt.strftime("%Y-%m-%d"):<12}{tr30:>14.2f}{err_in:>14.1f}{flag}')
