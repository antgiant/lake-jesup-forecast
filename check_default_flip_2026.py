"""What would the proposed fix (default to Personal 2.0 instead of NWS while there's not yet
enough same-event data, override to NWS only if NWS starts demonstrably winning the live 1-day-
ahead comparison) have produced for the real 2026 event specifically - both for peak accuracy and
for the day-to-day accuracy the live selector was actually built to track? Precomputes each day's
numbers once, then runs the selection logic twice (current shipped default=nws vs proposed
default=personal2) over the same precomputed data, so the comparison is exact, not approximate.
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
RESOLVE_K = 4  # 1-day-ahead, the shipped criterion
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
ACTUAL_PEAK = 9.231

print('Fetching real NWS bulletin history...')
nws_issuances = rvf.fetch_window(START - datetime.timedelta(days=1), END)
print(f'  {len(nws_issuances)} issuances fetched\n')

daily = {}
d = START
while d <= END:
    target_noon = datetime.datetime.combine(d, datetime.time(12))
    yesterday_noon = target_noon - datetime.timedelta(days=1)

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

    daily[d] = {
        'nws_err_1d': nws_err_1d, 'p2_err_1d': p2_err_1d,
        'nws_peak_miss': abs(ACTUAL_PEAK - nws_peak) if nws_peak is not None else None,
        'p2_peak_miss': abs(ACTUAL_PEAK - p2_peak) if p2_peak is not None else None,
    }
    print(f'  computed {d}')
    d += datetime.timedelta(days=1)

dates = sorted(daily)

def run(default_model):
    log = []
    rows = []
    for d in dates:
        nws_err, p2_err = daily[d]['nws_err_1d'], daily[d]['p2_err_1d']
        if nws_err is not None or p2_err is not None:
            log.append({'date': d, 'nws_err': nws_err, 'p2_err': p2_err})
        cutoff = d - datetime.timedelta(days=ROLLING_WINDOW_DAYS)
        log = [e for e in log if e['date'] >= cutoff]
        paired = [(e['nws_err'], e['p2_err']) for e in log if e['nws_err'] is not None and e['p2_err'] is not None]
        if len(paired) < MIN_RESOLVED_FOR_SWITCH:
            active = default_model
        else:
            nws_avg = sum(n for n, p in paired) / len(paired)
            p2_avg = sum(p for n, p in paired) / len(paired)
            active = 'personal2' if p2_avg < nws_avg else 'nws'
        rows.append((d, active))
    return rows

for default_model in ('nws', 'personal2'):
    rows = run(default_model)
    day_errs, peak_errs = [], []
    for d, active in rows:
        e = daily[d]['nws_err_1d'] if active == 'nws' else daily[d]['p2_err_1d']
        pm = daily[d]['nws_peak_miss'] if active == 'nws' else daily[d]['p2_peak_miss']
        if e is not None:
            day_errs.append(e)
        if pm is not None:
            peak_errs.append(pm)
    switches = sum(1 for i in range(1, len(rows)) if rows[i][1] != rows[i-1][1])
    label = 'SHIPPED (default=NWS)' if default_model == 'nws' else 'PROPOSED (default=Personal 2.0)'
    print(f'\n=== {label} ===')
    print(f'  day-by-day choice: ' + ' '.join(f'{d.strftime("%m/%d")}:{a[:1].upper()}' for d, a in rows))
    print(f'  mean 1-day-ahead |error| (chosen):  {sum(day_errs)/len(day_errs)*12:.2f} in')
    print(f'  mean peak |miss| (chosen):          {sum(peak_errs)/len(peak_errs)*12:.2f} in')
    print(f'  number of switches: {switches}')

nws_1d = [daily[d]['nws_err_1d'] for d in dates if daily[d]['nws_err_1d'] is not None]
p2_1d = [daily[d]['p2_err_1d'] for d in dates if daily[d]['p2_err_1d'] is not None]
nws_pk = [daily[d]['nws_peak_miss'] for d in dates if daily[d]['nws_peak_miss'] is not None]
p2_pk = [daily[d]['p2_peak_miss'] for d in dates if daily[d]['p2_peak_miss'] is not None]
print(f'\nFor reference - always NWS: 1-day-ahead={sum(nws_1d)/len(nws_1d)*12:.2f}in, peak={sum(nws_pk)/len(nws_pk)*12:.2f}in')
print(f'For reference - always Personal 2.0: 1-day-ahead={sum(p2_1d)/len(p2_1d)*12:.2f}in, peak={sum(p2_pk)/len(p2_pk)*12:.2f}in')
