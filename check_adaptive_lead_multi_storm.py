"""User's idea: instead of a FIXED resolution lead for deciding which model is currently winning,
scale the lead with the CURRENT rate of change - very fast (still-accelerating event) uses the
model's max range (8 days/k=32, since long-range extrapolation skill is what actually matters when
things are moving fast), slowing down progressively shortens the lead toward 1 day (k=4) as
conditions approach steady-state. Tested across ALL 6 named storms, not just 2026 - a signal that
looks good on one event and falls apart on others is exactly the failure mode this project has hit
before (trail_rain30, see AGENTS.md).

Rate-of-change bands use the SAME order of magnitude already established and validated for this
exact purpose - STORM_THRESHOLDS in backtest_personal2.py (0.12-0.17 ft/day marks the 95th
percentile "storm regime" cutoff for Harney/Monroe) - scaled for Jesup's own (more damped) rate.
FAST (>=0.15 ft/day) -> k=32 (8 days), MEDIUM (0.05-0.15) -> k=16 (4 days), SLOW (<0.05) -> k=4
(1 day). Each storm's rolling log resets independently - this is a per-event mechanism, not a
running total across unrelated floods.
"""
import datetime
import backtest_personal2 as bt
import fetch_rvf_history as rvf
from baked_personal2_coefficients import (
    WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM,
    WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY,
)

DAY1_STEPS = 4
BLEND_LOW, BLEND_HIGH = 0.1, 0.5
BIAS_HALF_LIFE_DAYS = 8.0
MAX_HORIZON_STEPS = 32
ROLLING_WINDOW_DAYS = 10
MIN_RESOLVED_FOR_SWITCH = 3
FAST_FT_PER_DAY = 0.15
MEDIUM_FT_PER_DAY = 0.05

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def p2_predict(issue_dt, k):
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

def p2_predict_peak(issue_dt):
    best = None
    for k in range(1, MAX_HORIZON_STEPS + 1):
        j = p2_predict(issue_dt, k)
        if j is not None and (best is None or j > best):
            best = j
    return best

def nws_predict_peak(issuance):
    if not issuance['harney'] or not issuance['monroe'] or not issuance['harney_now'] or not issuance['monroe_now']:
        return None
    h_now_dt, h_now_val = issuance['harney_now']
    m_now_dt, m_now_val = issuance['monroe_now']
    actual_now = bt.jesup_daily.get(h_now_dt.date())
    if actual_now is None:
        return None
    bias = actual_now - bt.jesup_translate(h_now_val, m_now_val)
    m_by_dt = dict(issuance['monroe'])
    best = None
    for dt, h_val in issuance['harney']:
        if dt not in m_by_dt:
            continue
        j = bt.jesup_translate(h_val, m_by_dt[dt]) + bias
        if best is None or j > best:
            best = j
    return best

def nws_predict_at_lead(issuance, lead_hours):
    if not issuance['harney'] or not issuance['monroe'] or not issuance['harney_now'] or not issuance['monroe_now']:
        return None
    h_now_dt, h_now_val = issuance['harney_now']
    m_now_dt, m_now_val = issuance['monroe_now']
    actual_now = bt.jesup_daily.get(h_now_dt.date())
    if actual_now is None:
        return None
    bias = actual_now - bt.jesup_translate(h_now_val, m_now_val)
    m_by_dt = dict(issuance['monroe'])
    target = issuance['issued_utc'] + datetime.timedelta(hours=lead_hours)
    best = None
    for dt, h_val in issuance['harney']:
        if dt not in m_by_dt:
            continue
        if best is None or abs((dt - target).total_seconds()) < abs((best[0] - target).total_seconds()):
            best = (dt, h_val, m_by_dt[dt])
    if best is None or abs((best[0] - target).total_seconds()) > 9 * 3600:
        return None
    return bt.jesup_translate(best[1], best[2]) + bias

def nearest_key(series, target, tol_hours=12):
    candidates = [d for d in series if abs((d - target).total_seconds()) <= tol_hours * 3600]
    return min(candidates, key=lambda d: abs((d - target).total_seconds())) if candidates else None

def jesup_rate(d):
    """Simple centered 2-day rate (ft/day) off the real daily series - smooth enough to not be
    pure noise, responsive enough to track a real accelerating/decelerating event."""
    v1, v0 = bt.jesup_daily.get(d - datetime.timedelta(days=1)), bt.jesup_daily.get(d + datetime.timedelta(days=1))
    if v1 is None or v0 is None:
        return None
    return (v0 - v1) / 2.0

def lead_for_rate(rate):
    r = abs(rate) if rate is not None else 0.0
    if r >= FAST_FT_PER_DAY:
        return 32
    if r >= MEDIUM_FT_PER_DAY:
        return 16
    return 4

STORMS = list(bt.events) + [('2026-11-30', '2026 ("Kyle")', 10)]
peak_dates = {}
for date_str, label, win in STORMS:
    anchor = datetime.date.fromisoformat(date_str)
    window = [dd for dd in bt.jesup_daily if abs((dd - anchor).days) <= win]
    peak_dates[label] = max(window, key=lambda dd: bt.jesup_daily[dd])

print('Fetching real NWS bulletin history for all 6 storms...')
nws_cache = {}
for date_str, label, win in STORMS:
    peak_anchor = peak_dates[label]
    start = peak_anchor - datetime.timedelta(days=10)
    end = peak_anchor + datetime.timedelta(days=3)
    nws_cache[label] = rvf.fetch_window(start, end)
    print(f'  {label}: {len(nws_cache[label])} issuances')

overall_adaptive, overall_fixed1, overall_nws, overall_p2 = [], [], [], []
overall_adaptive_agree = overall_adaptive_both = 0
overall_fixed1_agree = overall_fixed1_both = 0

for date_str, label, win in STORMS:
    peak_date = peak_dates[label]
    actual_peak = bt.jesup_daily[peak_date]
    start = peak_date - datetime.timedelta(days=10)
    end = peak_date + datetime.timedelta(days=3)

    log_adaptive, log_fixed1 = [], []
    storm_adaptive, storm_fixed1, storm_nws, storm_p2 = [], [], [], []
    adaptive_agree = adaptive_both = fixed1_agree = fixed1_both = 0

    d = start
    while d <= end:
        target_noon = datetime.datetime.combine(d, datetime.time(12))
        p2_issue_dt = nearest_key(bt.harney, target_noon)
        nearby = sorted((iss for iss in nws_cache[label] if abs((iss['issued_utc'] - target_noon).total_seconds()) <= 18 * 3600),
                        key=lambda iss: abs((iss['issued_utc'] - target_noon).total_seconds()))

        p2_peak = p2_predict_peak(p2_issue_dt) if p2_issue_dt else None
        nws_peak = None
        for iss in nearby:
            pred = nws_predict_peak(iss)
            if pred is not None:
                nws_peak = pred
                break
        p2_peak_miss = abs(actual_peak - p2_peak) if p2_peak is not None else None
        nws_peak_miss = abs(actual_peak - nws_peak) if nws_peak is not None else None

        rate = jesup_rate(d)
        adaptive_k = lead_for_rate(rate)

        def resolve(lead_steps):
            lead_days = lead_steps / 4.0
            issue_past = target_noon - datetime.timedelta(days=lead_days)
            p2_issue_past = nearest_key(bt.harney, issue_past)
            actual_today = bt.jesup_daily.get(d)
            p2_pred = p2_predict(p2_issue_past, lead_steps) if p2_issue_past else None
            p2_err = abs(actual_today - p2_pred) if (p2_pred is not None and actual_today is not None) else None
            nearby_past = sorted((iss for iss in nws_cache[label] if abs((iss['issued_utc'] - issue_past).total_seconds()) <= 18 * 3600),
                                  key=lambda iss: abs((iss['issued_utc'] - issue_past).total_seconds()))
            nws_err = None
            for iss in nearby_past:
                pred = nws_predict_at_lead(iss, lead_days * 24)
                if pred is not None and actual_today is not None:
                    nws_err = abs(actual_today - pred)
                    break
            return nws_err, p2_err

        def pick(log, nws_err, p2_err):
            if nws_err is not None or p2_err is not None:
                log.append({'date': d, 'nws_err': nws_err, 'p2_err': p2_err})
            cutoff = d - datetime.timedelta(days=ROLLING_WINDOW_DAYS)
            log[:] = [e for e in log if e['date'] >= cutoff]
            paired = [(e['nws_err'], e['p2_err']) for e in log if e['nws_err'] is not None and e['p2_err'] is not None]
            if len(paired) < MIN_RESOLVED_FOR_SWITCH:
                return 'nws'
            nws_avg = sum(n for n, p in paired) / len(paired)
            p2_avg = sum(p for n, p in paired) / len(paired)
            return 'personal2' if p2_avg < nws_avg else 'nws'

        nws_err_a, p2_err_a = resolve(adaptive_k)
        active_adaptive = pick(log_adaptive, nws_err_a, p2_err_a)
        nws_err_f, p2_err_f = resolve(4)
        active_fixed1 = pick(log_fixed1, nws_err_f, p2_err_f)

        chosen_adaptive = nws_peak_miss if active_adaptive == 'nws' else p2_peak_miss
        chosen_fixed1 = nws_peak_miss if active_fixed1 == 'nws' else p2_peak_miss
        if chosen_adaptive is not None:
            storm_adaptive.append(chosen_adaptive)
        if chosen_fixed1 is not None:
            storm_fixed1.append(chosen_fixed1)
        if nws_peak_miss is not None:
            storm_nws.append(nws_peak_miss)
        if p2_peak_miss is not None:
            storm_p2.append(p2_peak_miss)

        if nws_peak_miss is not None and p2_peak_miss is not None:
            better = 'nws' if nws_peak_miss < p2_peak_miss else ('personal2' if p2_peak_miss < nws_peak_miss else active_adaptive)
            adaptive_both += 1
            fixed1_both += 1
            if better == active_adaptive:
                adaptive_agree += 1
            if better == active_fixed1:
                fixed1_agree += 1

        d += datetime.timedelta(days=1)

    def mean(xs):
        return sum(xs) / len(xs) if xs else float('nan')
    print(f'\n{label}: n_days={len(storm_adaptive)}  '
          f'adaptive={mean(storm_adaptive)*12:.2f}in  fixed1={mean(storm_fixed1)*12:.2f}in  '
          f'alwaysNWS={mean(storm_nws)*12:.2f}in  alwaysP2={mean(storm_p2)*12:.2f}in  '
          f'adaptive-agree={adaptive_agree}/{adaptive_both}  fixed1-agree={fixed1_agree}/{fixed1_both}')
    overall_adaptive.extend(storm_adaptive)
    overall_fixed1.extend(storm_fixed1)
    overall_nws.extend(storm_nws)
    overall_p2.extend(storm_p2)
    overall_adaptive_agree += adaptive_agree
    overall_adaptive_both += adaptive_both
    overall_fixed1_agree += fixed1_agree
    overall_fixed1_both += fixed1_both

def mean(xs):
    return sum(xs) / len(xs) if xs else float('nan')
print('\n=== OVERALL across all 6 storms ===')
print(f'mean peak |miss|: adaptive-lead selector = {mean(overall_adaptive)*12:.2f}in')
print(f'mean peak |miss|: fixed 1-day selector   = {mean(overall_fixed1)*12:.2f}in')
print(f'mean peak |miss|: always NWS              = {mean(overall_nws)*12:.2f}in')
print(f'mean peak |miss|: always Personal 2.0      = {mean(overall_p2)*12:.2f}in')
print(f'adaptive agreement rate: {overall_adaptive_agree}/{overall_adaptive_both} ({100*overall_adaptive_agree/overall_adaptive_both:.0f}%)')
print(f'fixed-1-day agreement rate: {overall_fixed1_agree}/{overall_fixed1_both} ({100*overall_fixed1_agree/overall_fixed1_both:.0f}%)')
