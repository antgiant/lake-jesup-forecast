"""Does a longer resolution lead (used only to DECIDE which model is winning, not to delay how
often the decision updates) track peak-accuracy better than the 1-day-ahead criterion the shipped
selector currently uses? Tested 1/3/4-day resolution leads against the real 2026 event, scored
both ways: mean resulting peak-miss, and how often the resolution-lead's own pick agrees with
which model actually had the smaller peak-miss that day.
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
RESOLVE_LEADS_DAYS = [1, 3, 4]  # candidates to compare against the shipped 1-day-ahead criterion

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

START = datetime.date(2026, 11, 16)
END = datetime.date(2026, 12, 9)
ACTUAL_PEAK = 9.231

print('Fetching real NWS bulletin history...')
nws_issuances = rvf.fetch_window(START - datetime.timedelta(days=1), END)
print(f'  {len(nws_issuances)} issuances fetched\n')

# Precompute, once, every day's: resolve-lead errors at each candidate lead, AND peak predictions/
# misses for both models - reused across all RESOLVE_LEADS_DAYS trials so the expensive model
# evaluation only happens once per day, not once per candidate.
daily = {}
d = START
while d <= END:
    target_noon = datetime.datetime.combine(d, datetime.time(12))
    p2_issue_dt = nearest_key(bt.harney, target_noon)
    nearby = sorted((iss for iss in nws_issuances if abs((iss['issued_utc'] - target_noon).total_seconds()) <= 18 * 3600),
                     key=lambda iss: abs((iss['issued_utc'] - target_noon).total_seconds()))
    nws_iss = nearby[0] if nearby else None

    p2_peak = p2_predict_peak(p2_issue_dt) if p2_issue_dt else None
    nws_peak = None
    for iss in nearby:
        pred = nws_predict_peak(iss)
        if pred is not None:
            nws_peak = pred
            break

    resolve_errs = {}  # lead_days -> (nws_err_for_that_day, p2_err_for_that_day), resolved AGAINST TODAY
    for lead_days in RESOLVE_LEADS_DAYS:
        issue_day_ago = target_noon - datetime.timedelta(days=lead_days)
        p2_issue_past = nearest_key(bt.harney, issue_day_ago)
        actual_today = bt.jesup_daily.get(d)
        p2_pred = p2_predict(p2_issue_past, lead_days * 4) if p2_issue_past else None
        p2_err = abs(actual_today - p2_pred) if (p2_pred is not None and actual_today is not None) else None

        nearby_past = sorted((iss for iss in nws_issuances if abs((iss['issued_utc'] - issue_day_ago).total_seconds()) <= 18 * 3600),
                              key=lambda iss: abs((iss['issued_utc'] - issue_day_ago).total_seconds()))
        nws_err = None
        for iss in nearby_past:
            pred = nws_predict_at_lead(iss, lead_days * 24)
            if pred is not None and actual_today is not None:
                nws_err = abs(actual_today - pred)
                break
        resolve_errs[lead_days] = (nws_err, p2_err)

    daily[d] = {
        'p2_peak_miss': abs(ACTUAL_PEAK - p2_peak) if p2_peak is not None else None,
        'nws_peak_miss': abs(ACTUAL_PEAK - nws_peak) if nws_peak is not None else None,
        'resolve_errs': resolve_errs,
    }
    print(f'  computed {d}')
    d += datetime.timedelta(days=1)

dates = sorted(daily)
for lead_days in RESOLVE_LEADS_DAYS:
    log = []
    chosen_misses, agreements, both_n = [], 0, 0
    for d in dates:
        nws_err, p2_err = daily[d]['resolve_errs'][lead_days]
        if nws_err is not None or p2_err is not None:
            log.append({'date': d, 'nws_err': nws_err, 'p2_err': p2_err})
        cutoff = d - datetime.timedelta(days=ROLLING_WINDOW_DAYS)
        log = [e for e in log if e['date'] >= cutoff]
        paired = [(e['nws_err'], e['p2_err']) for e in log if e['nws_err'] is not None and e['p2_err'] is not None]
        if len(paired) < MIN_RESOLVED_FOR_SWITCH:
            active = 'nws'
        else:
            nws_avg = sum(n for n, p in paired) / len(paired)
            p2_avg = sum(p for n, p in paired) / len(paired)
            active = 'personal2' if p2_avg < nws_avg else 'nws'

        nm, pm = daily[d]['nws_peak_miss'], daily[d]['p2_peak_miss']
        chosen_miss = nm if active == 'nws' else pm
        if chosen_miss is not None:
            chosen_misses.append(chosen_miss)
        if nm is not None and pm is not None:
            both_n += 1
            better = 'nws' if nm < pm else ('personal2' if pm < nm else active)
            if better == active:
                agreements += 1

    print(f'\n=== resolution lead = {lead_days} day(s) ===')
    print(f'  mean peak |miss| using this lead to choose: {sum(chosen_misses)/len(chosen_misses)*12:.2f} in')
    print(f'  agreement with true better-peak-predictor that day: {agreements}/{both_n} ({100*agreements/both_n:.0f}%)')

all_nws = [daily[d]['nws_peak_miss'] for d in dates if daily[d]['nws_peak_miss'] is not None]
all_p2 = [daily[d]['p2_peak_miss'] for d in dates if daily[d]['p2_peak_miss'] is not None]
print(f'\nFor reference: always NWS = {sum(all_nws)/len(all_nws)*12:.2f} in, always Personal 2.0 = {sum(all_p2)/len(all_p2)*12:.2f} in')
