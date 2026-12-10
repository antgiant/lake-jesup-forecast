"""Instead of winner-take-all model selection, blend BOTH models' predictions weighted by their
recent relative accuracy (inverse rolling-error weighting) - using the exact same rolling log
already built for the selector, just turned into continuous weights instead of a binary pick.
Before there's enough same-event data (same MIN_RESOLVED_FOR_SWITCH threshold), weight fully
toward Personal 2.0 (the already-established better default - see AGENTS.md). Tested against the
real 2026 event: does blending beat picking a single winner?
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
RESOLVE_K = 4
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
    nws_pred_1d, nws_err_1d = None, None
    for iss in nearby_y:
        pred = nws_predict_1day(iss)
        if pred is not None and actual_today is not None:
            nws_pred_1d = pred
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
        'nws_pred_1d': nws_pred_1d, 'p2_pred_1d': p2_pred_1d, 'actual_today': actual_today,
        'nws_peak': nws_peak, 'p2_peak': p2_peak,
    }
    print(f'  computed {d}')
    d += datetime.timedelta(days=1)

dates = sorted(daily)

def weights_from_log(log):
    """Inverse-rolling-error weights, normalized to sum 1 - full weight on Personal 2.0 until
    there's enough same-event data, same MIN_RESOLVED_FOR_SWITCH threshold the selector uses."""
    paired = [(e['nws_err'], e['p2_err']) for e in log if e['nws_err'] is not None and e['p2_err'] is not None]
    if len(paired) < MIN_RESOLVED_FOR_SWITCH:
        return 0.0, 1.0  # w_nws, w_p2
    nws_avg = sum(n for n, p in paired) / len(paired)
    p2_avg = sum(p for n, p in paired) / len(paired)
    # floor against a zero-error average causing a divide-by-zero / infinite weight
    inv_nws, inv_p2 = 1.0 / max(nws_avg, 0.01), 1.0 / max(p2_avg, 0.01)
    total = inv_nws + inv_p2
    return inv_nws / total, inv_p2 / total

log = []
day_errs_winner, day_errs_blend = [], []
peak_errs_winner, peak_errs_blend = [], []
print(f'{"date":<12}{"w_nws":>7}{"w_p2":>7}{"blend 1d err(in)":>18}{"winner 1d err(in)":>19}{"blend peak miss(in)":>21}{"winner peak miss(in)":>22}')
for d in dates:
    w_nws, w_p2 = weights_from_log(log)

    row = daily[d]
    # --- 1-day-ahead: blend vs winner-take-all (winner = higher weight, i.e. same selector as before) ---
    if row['nws_pred_1d'] is not None and row['p2_pred_1d'] is not None and row['actual_today'] is not None:
        blend_pred_1d = w_nws * row['nws_pred_1d'] + w_p2 * row['p2_pred_1d']
        blend_err_1d = abs(row['actual_today'] - blend_pred_1d)
        winner_err_1d = row['nws_err_1d'] if w_nws > w_p2 else row['p2_err_1d']
        day_errs_blend.append(blend_err_1d)
        day_errs_winner.append(winner_err_1d)
    else:
        blend_err_1d = winner_err_1d = None

    # --- peak: blend vs winner-take-all ---
    if row['nws_peak'] is not None and row['p2_peak'] is not None:
        blend_peak = w_nws * row['nws_peak'] + w_p2 * row['p2_peak']
        blend_peak_miss = abs(ACTUAL_PEAK - blend_peak)
        winner_peak_miss = abs(ACTUAL_PEAK - row['nws_peak']) if w_nws > w_p2 else abs(ACTUAL_PEAK - row['p2_peak'])
        peak_errs_blend.append(blend_peak_miss)
        peak_errs_winner.append(winner_peak_miss)
    else:
        blend_peak_miss = winner_peak_miss = None

    b1 = f'{blend_err_1d*12:.2f}' if blend_err_1d is not None else 'n/a'
    w1 = f'{winner_err_1d*12:.2f}' if winner_err_1d is not None else 'n/a'
    bp = f'{blend_peak_miss*12:.1f}' if blend_peak_miss is not None else 'n/a'
    wp = f'{winner_peak_miss*12:.1f}' if winner_peak_miss is not None else 'n/a'
    print(f'{d.isoformat():<12}{w_nws:>7.2f}{w_p2:>7.2f}{b1:>18}{w1:>19}{bp:>21}{wp:>22}')

    if row['nws_err_1d'] is not None or row['p2_err_1d'] is not None:
        log.append({'date': d, 'nws_err': row['nws_err_1d'], 'p2_err': row['p2_err_1d']})
    cutoff = d - datetime.timedelta(days=ROLLING_WINDOW_DAYS)
    log = [e for e in log if e['date'] >= cutoff]

print(f'\nmean 1-day-ahead |error|: blend = {sum(day_errs_blend)/len(day_errs_blend)*12:.2f}in   '
      f'winner-take-all = {sum(day_errs_winner)/len(day_errs_winner)*12:.2f}in')
print(f'mean peak |miss|:        blend = {sum(peak_errs_blend)/len(peak_errs_blend)*12:.2f}in   '
      f'winner-take-all = {sum(peak_errs_winner)/len(peak_errs_winner)*12:.2f}in')
