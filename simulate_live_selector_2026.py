"""What would the live model-selector have actually done during the real 2026 "Kyle" flood? Replays
the EXACT same mechanism now shipped in build_social_graphic_data.py (choose_active_model: rolling
10-day window, >=3 paired resolved comparisons before switching off the NWS default) day-by-day
from 2 weeks before the crest through now, using REAL historical data for both models - NWS via
the real archived bulletins (fetch_rvf_history.py), Personal 2.0 via the frozen production baked
coefficients (zero leakage, same as every other retrospective this session).

Each simulated "day", both models' 1-day-ahead prediction FOR THAT DAY (made the day before) is
resolved against the real actual, fed into the same rolling-log/switch logic, and the resulting
"active model that day" is recorded - then compared against what always-NWS and always-Personal-
2.0 would have produced, to see whether the switching mechanism actually helped or just mostly
rode with one model.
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
RESOLVE_K = 4  # 1-day-ahead, same as the live mechanism's own resolution lead
ROLLING_WINDOW_DAYS = 10
MIN_RESOLVED_FOR_SWITCH = 3

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def p2_predict_1day(issue_dt):
    storm = bt.is_storm_regime(issue_dt)
    bias = bt.live_bias(issue_dt)
    if bias is None:
        return None
    k = RESOLVE_K
    h_ord = bt.predict_ahead(HARNEY_BETA_ORDINARY[k], bt.harney, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_H_ORDINARY[k])
    h_st = bt.predict_ahead(HARNEY_BETA_STORM[k], bt.harney, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_H_STORM[k])
    m_ord = bt.predict_ahead(MONROE_BETA_ORDINARY[k], bt.monroe, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_M_ORDINARY[k])
    m_st = bt.predict_ahead(MONROE_BETA_STORM[k], bt.monroe, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_M_STORM[k])
    if None in (h_ord, h_st, m_ord, m_st):
        return None
    blend = 1.0 if storm else 0.0  # k==DAY1_STEPS: binary, same as production
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return bt.jesup_translate(h, m) + decayed_bias(bias, k)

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
    # nearest forecast point to +24h from this issuance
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

print('Fetching real NWS bulletin history for the simulation window...')
nws_issuances = rvf.fetch_window(START - datetime.timedelta(days=1), END)
print(f'  {len(nws_issuances)} issuances fetched')

log = []  # rolling log, same shape as the live mechanism
timeline = []  # (date, active_model, nws_err, p2_err)

d = START
while d <= END:
    target_noon = datetime.datetime.combine(d, datetime.time(12))

    # --- resolve TODAY's now-known actual against yesterday's 1-day-ahead call from each model ---
    yesterday_noon = target_noon - datetime.timedelta(days=1)
    p2_issue_dt = nearest_key(bt.harney, yesterday_noon)
    p2_pred = p2_predict_1day(p2_issue_dt) if p2_issue_dt else None
    actual_today = bt.jesup_daily.get(d)
    p2_err = abs(actual_today - p2_pred) if (p2_pred is not None and actual_today is not None) else None

    nearby = sorted((iss for iss in nws_issuances if abs((iss['issued_utc'] - yesterday_noon).total_seconds()) <= 18 * 3600),
                     key=lambda iss: abs((iss['issued_utc'] - yesterday_noon).total_seconds()))
    nws_err = None
    for iss in nearby:
        pred = nws_predict_1day(iss)
        if pred is not None and actual_today is not None:
            nws_err = abs(actual_today - pred)
            break

    # --- same selection logic as choose_active_model() in build_social_graphic_data.py ---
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

    timeline.append((d, active, nws_err, p2_err))
    d += datetime.timedelta(days=1)

print(f'\n{"date":<12}{"active":>10}{"nws 1d err(in)":>16}{"p2.0 1d err(in)":>17}{"whichever-active err(in)":>26}')
active_errs, nws_errs, p2_errs = [], [], []
for d, active, nws_err, p2_err in timeline:
    chosen_err = nws_err if active == 'nws' else p2_err
    nws_s = f'{nws_err*12:.2f}' if nws_err is not None else 'n/a'
    p2_s = f'{p2_err*12:.2f}' if p2_err is not None else 'n/a'
    chosen_s = f'{chosen_err*12:.2f}' if chosen_err is not None else 'n/a'
    print(f'{d.isoformat():<12}{active:>10}{nws_s:>16}{p2_s:>17}{chosen_s:>26}')
    if chosen_err is not None:
        active_errs.append(chosen_err)
    if nws_err is not None:
        nws_errs.append(nws_err)
    if p2_err is not None:
        p2_errs.append(p2_err)

print(f'\nmean 1-day-ahead |error| over the whole window:')
print(f'  always NWS:        {sum(nws_errs)/len(nws_errs)*12:.2f} in  (n={len(nws_errs)})')
print(f'  always Personal 2.0: {sum(p2_errs)/len(p2_errs)*12:.2f} in  (n={len(p2_errs)})')
print(f'  live selector (actual mechanism): {sum(active_errs)/len(active_errs)*12:.2f} in  (n={len(active_errs)})')
switches = sum(1 for i in range(1, len(timeline)) if timeline[i][1] != timeline[i-1][1])
print(f'  number of switches over the window: {switches}')
