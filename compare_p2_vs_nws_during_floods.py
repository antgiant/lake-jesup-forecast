"""Rigorous answer to: during a flood event, has Personal 2.0 or NWS been more accurate against
reality? User wants to know before deciding whether to switch the social card's forecast source
from NWS to Personal 2.0.

For each of the 6 named storms this project tracks (Fay 2008, Irma 2017, Ian 2022, Nicole 2022,
Milton 2024, the 2026 "Kyle" event), at issue times 1-8 days before that storm's own actual peak
(same convention as peak_accuracy_by_lead.py, exclude_window_for'd to avoid leakage into Personal
2.0's baked coefficients): compute what EACH model would have predicted for the eventual peak, and
compare both to the real recorded peak.

Personal 2.0: production baked coefficients + regime-hybrid blend + bias-decay (same machinery
verified bit-for-bit identical to production this session).
NWS: the REAL historical deterministic forecast, reconstructed from NOAA's own archived text
bulletins (fetch_rvf_history.py) - not a simulation, not Personal 1.0's reuse of current
conditions. The nearest-available real issuance to each target issue time is used (falling back to
the next-nearest if the closest one is empty/gauge-offline, same robustness as the 2026
retrospective), translated through the identical jesup_translate + live-bias (flat, no decay) path
build_fan_chart_data.py's own NWS path already uses.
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
STEPS_PER_DAY = 4

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def p2_predict_peak(issue_dt, k, train_dates):
    """Personal 2.0's predicted Jesup level at issue_dt+k (native production path)."""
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

def nws_predict_peak(issuance):
    """NWS's own predicted PEAK (max of its own trajectory) from one real historical issuance -
    pairs Harney/Monroe by matching UTC timestamp (same grid in both per fetch_rvf_history.py),
    translates, anchors with a flat bias from this bulletin's own printed current readings (same
    convention build_fan_chart_data.py's live NWS path already uses - no decay)."""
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

def nearest_key(series, target, tol_hours=12):
    candidates = [d for d in series if abs((d - target).total_seconds()) <= tol_hours * 3600]
    if not candidates:
        return None
    return min(candidates, key=lambda d: abs((d - target).total_seconds()))

STORMS = list(bt.events) + [('2026-11-30', '2026 ("Kyle")', 10)]
LEAD_DAYS = list(range(1, 9))

# Same peak-finding convention as peak_accuracy_by_lead.py (and bt.peak_dates itself) - computed
# fresh here for ALL 6 storms (not just the 5 bt.peak_dates already covers) so the 2026 event uses
# the identical method, not a special-cased fallback.
peak_dates = {}
for date_str, label, win in STORMS:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in bt.jesup_daily if abs((d - anchor).days) <= win]
    peak_dates[label] = max(window, key=lambda d: bt.jesup_daily[d])

print('Fetching real NWS bulletin history for all 6 storms (this hits the IEM archive many '
      'times - will take a few minutes)...')
nws_cache = {}  # storm_label -> list of parsed issuances
for date_str, label, win in STORMS:
    peak_anchor = peak_dates[label]
    start = peak_anchor - datetime.timedelta(days=10)
    end = peak_anchor + datetime.timedelta(days=3)
    nws_cache[label] = rvf.fetch_window(start, end)
    print(f'  {label}: {len(nws_cache[label])} issuances fetched ({start} to {end})')

print()
results = []  # (storm, day, p2_miss_in, nws_miss_in)
for date_str, label, win in STORMS:
    peak_date = peak_dates[label]
    actual_peak = bt.jesup_daily[peak_date]
    excl = [bt.exclude_window_for(peak_date)]
    train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

    for day in LEAD_DAYS:
        k = day * STEPS_PER_DAY
        issue_dt_target = datetime.datetime.combine(peak_date, datetime.time(12)) - datetime.timedelta(days=day)
        p2_issue_dt = nearest_key(bt.harney, issue_dt_target)
        p2_miss = None
        if p2_issue_dt is not None:
            pred = p2_predict_peak(p2_issue_dt, k, train_dates)
            if pred is not None:
                p2_miss = (actual_peak - pred) * 12

        nws_miss = None
        candidates = sorted(nws_cache[label], key=lambda iss: abs((iss['issued_utc'] - issue_dt_target).total_seconds()))
        for iss in candidates:
            if abs((iss['issued_utc'] - issue_dt_target).total_seconds()) > 18 * 3600:
                break
            pred = nws_predict_peak(iss)
            if pred is not None:
                nws_miss = (actual_peak - pred) * 12
                break

        results.append((label, day, p2_miss, nws_miss))

print(f'{"storm":<16}{"day":>4}{"P2.0 miss(in)":>16}{"NWS miss(in)":>15}{"better":>10}')
for label, day, p2_miss, nws_miss in results:
    p2_s = f'{p2_miss:+.1f}' if p2_miss is not None else 'n/a'
    nws_s = f'{nws_miss:+.1f}' if nws_miss is not None else 'n/a'
    if p2_miss is not None and nws_miss is not None:
        better = 'P2.0' if abs(p2_miss) < abs(nws_miss) else ('NWS' if abs(nws_miss) < abs(p2_miss) else 'tie')
    else:
        better = ''
    print(f'{label:<16}{day:>4}{p2_s:>16}{nws_s:>15}{better:>10}')

print('\n--- Aggregate (storm-window only, days 1-8) ---')
both = [(p2, nws) for _, _, p2, nws in results if p2 is not None and nws is not None]
if both:
    p2_mae = sum(abs(p) for p, n in both) / len(both)
    nws_mae = sum(abs(n) for p, n in both) / len(both)
    p2_wins = sum(1 for p, n in both if abs(p) < abs(n))
    nws_wins = sum(1 for p, n in both if abs(n) < abs(p))
    ties = len(both) - p2_wins - nws_wins
    print(f'n (both available) = {len(both)}')
    print(f'mean|miss|: Personal 2.0 = {p2_mae:.2f}in   NWS = {nws_mae:.2f}in')
    print(f'head-to-head: Personal 2.0 better {p2_wins}x, NWS better {nws_wins}x, tie {ties}x')

print('\n--- By lead day ---')
for day in LEAD_DAYS:
    rows = [(p, n) for lbl, d, p, n in results if d == day and p is not None and n is not None]
    if not rows:
        continue
    p2_mae = sum(abs(p) for p, n in rows) / len(rows)
    nws_mae = sum(abs(n) for p, n in rows) / len(rows)
    print(f'day {day}: n={len(rows)}  P2.0 mean|miss|={p2_mae:.2f}in  NWS mean|miss|={nws_mae:.2f}in')

print('\n--- By storm ---')
for date_str, label, win in STORMS:
    rows = [(p, n) for lbl, d, p, n in results if lbl == label and p is not None and n is not None]
    if not rows:
        print(f'{label}: no overlapping data')
        continue
    p2_mae = sum(abs(p) for p, n in rows) / len(rows)
    nws_mae = sum(abs(n) for p, n in rows) / len(rows)
    print(f'{label:<16} n={len(rows)}  P2.0 mean|miss|={p2_mae:.2f}in  NWS mean|miss|={nws_mae:.2f}in')
