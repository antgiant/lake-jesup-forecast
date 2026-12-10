"""Does picking a model based on short-lead (1-day-ahead) accuracy actually serve as a good proxy
for who predicts the eventual PEAK HEIGHT better - the thing the social card's hero stat actually
shows? These aren't guaranteed to be the same skill. Replays the exact same day-by-day selector
timeline as simulate_live_selector_2026.py, but this time scores each day's CHOICE by that day's
own peak-height prediction (max of its full forecast trajectory) against the real eventual peak,
not by next-day accuracy.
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
RESOLVE_K = 4  # 1-day-ahead - same lead the live selector itself uses to pick a model
MAX_HORIZON_STEPS = 32
ROLLING_WINDOW_DAYS = 10
MIN_RESOLVED_FOR_SWITCH = 3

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

def nws_predict_1day(issuance):
    if not issuance['harney'] or not issuance['monroe'] or not issuance['harney_now'] or not issuance['monroe_now']:
        return None
    h_now_dt, h_now_val = issuance['harney_now']
    m_now_dt, m_now_val = issuance['monroe_now']
    actual_now = bt.jesup_daily.get(h_now_dt.date())
    if actual_now is None:
        return None
    bias = actual_now - bt.jesup_translate(h_now_val, m_now_val)
    m_by_dt = dict(issuance['monroe'])
    target = issuance['issued_utc'] + datetime.timedelta(hours=24)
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
ACTUAL_PEAK = 9.231  # established earlier this session, Jesup's real recorded peak this event

print('Fetching real NWS bulletin history...')
nws_issuances = rvf.fetch_window(START - datetime.timedelta(days=1), END)
print(f'  {len(nws_issuances)} issuances fetched\n')

log = []
rows = []  # (date, active_model, chosen_peak_miss, nws_peak_miss, p2_peak_miss, 1day_choice_was_better_for_peak)

d = START
while d <= END:
    target_noon = datetime.datetime.combine(d, datetime.time(12))
    yesterday_noon = target_noon - datetime.timedelta(days=1)

    # --- same 1-day-ahead resolution the live selector actually uses to pick a model ---
    p2_issue_dt_y = nearest_key(bt.harney, yesterday_noon)
    p2_pred_1d = p2_predict(p2_issue_dt_y, RESOLVE_K) if p2_issue_dt_y else None
    actual_today = bt.jesup_daily.get(d)
    p2_err_1d = abs(actual_today - p2_pred_1d) if (p2_pred_1d is not None and actual_today is not None) else None

    nearby_y = sorted((iss for iss in nws_issuances if abs((iss['issued_utc'] - yesterday_noon).total_seconds()) <= 18 * 3600),
                       key=lambda iss: abs((iss['issued_utc'] - yesterday_noon).total_seconds()))
    nws_err_1d = None
    for iss in nearby_y:
        pred = nws_predict_1day(iss)
        if pred is not None and actual_today is not None:
            nws_err_1d = abs(actual_today - pred)
            break

    if nws_err_1d is not None or p2_err_1d is not None:
        log.append({'date': d, 'nws_err': nws_err_1d, 'p2_err': p2_err_1d})
    cutoff = d - datetime.timedelta(days=ROLLING_WINDOW_DAYS)
    log = [e for e in log if e['date'] >= cutoff]
    paired = [(e['nws_err'], e['p2_err']) for e in log if e['nws_err'] is not None and e['p2_err'] is not None]
    if len(paired) < MIN_RESOLVED_FOR_SWITCH:
        active = 'nws'
    else:
        nws_avg = sum(n for n, p in paired) / len(paired)
        p2_avg = sum(p for n, p in paired) / len(paired)
        active = 'personal2' if p2_avg < nws_avg else 'nws'

    # --- NOW score that same day's CHOICE on peak-height accuracy instead ---
    p2_issue_dt = nearest_key(bt.harney, target_noon)
    p2_peak = p2_predict_peak(p2_issue_dt) if p2_issue_dt else None

    nearby = sorted((iss for iss in nws_issuances if abs((iss['issued_utc'] - target_noon).total_seconds()) <= 18 * 3600),
                     key=lambda iss: abs((iss['issued_utc'] - target_noon).total_seconds()))
    nws_peak = None
    for iss in nearby:
        pred = nws_predict_peak(iss)
        if pred is not None:
            nws_peak = pred
            break

    nws_peak_miss = abs(ACTUAL_PEAK - nws_peak) if nws_peak is not None else None
    p2_peak_miss = abs(ACTUAL_PEAK - p2_peak) if p2_peak is not None else None
    chosen_peak_miss = nws_peak_miss if active == 'nws' else p2_peak_miss

    rows.append((d, active, chosen_peak_miss, nws_peak_miss, p2_peak_miss))
    d += datetime.timedelta(days=1)

print(f'{"date":<12}{"1d-chose":>10}{"chosen peak miss(in)":>22}{"nws peak miss(in)":>19}{"p2.0 peak miss(in)":>21}{"1d-choice also better for peak?":>34}')
for d, active, chosen_miss, nws_miss, p2_miss in rows:
    chosen_s = f'{chosen_miss*12:.1f}' if chosen_miss is not None else 'n/a'
    nws_s = f'{nws_miss*12:.1f}' if nws_miss is not None else 'n/a'
    p2_s = f'{p2_miss*12:.1f}' if p2_miss is not None else 'n/a'
    agree = ''
    if nws_miss is not None and p2_miss is not None:
        better_for_peak = 'nws' if nws_miss < p2_miss else ('personal2' if p2_miss < nws_miss else 'tie')
        agree = 'YES' if better_for_peak == active else ('tie' if better_for_peak == 'tie' else 'no')
    print(f'{d.isoformat():<12}{active:>10}{chosen_s:>22}{nws_s:>19}{p2_s:>21}{agree:>34}')

chosen = [r[2] for r in rows if r[2] is not None]
nws_all = [r[3] for r in rows if r[3] is not None]
p2_all = [r[4] for r in rows if r[4] is not None]
both = [(r[3], r[4], r[1]) for r in rows if r[3] is not None and r[4] is not None]
agreements = sum(1 for nm, pm, active in both if (nm < pm and active == 'nws') or (pm < nm and active == 'personal2'))

print(f'\nmean PEAK-height |miss| over the whole window:')
print(f'  always NWS:          {sum(nws_all)/len(nws_all)*12:.2f} in  (n={len(nws_all)})')
print(f'  always Personal 2.0: {sum(p2_all)/len(p2_all)*12:.2f} in  (n={len(p2_all)})')
print(f'  live selector (1-day-ahead-based choice): {sum(chosen)/len(chosen)*12:.2f} in  (n={len(chosen)})')
print(f'\nDid the 1-day-ahead-based choice also happen to be the better peak-predictor that day? '
      f'{agreements}/{len(both)} ({100*agreements/len(both):.0f}%)')
