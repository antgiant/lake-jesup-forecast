"""One-off retrospective: how did Personal 2.0 AND NWS compare to reality across the 2026
Thanksgiving ("Kyle") flood, from ~2 weeks before its crest (2026-11-30) through now?

Personal 2.0: reuses backtest_personal2.py's own feature/predict machinery (verified bit-for-bit
identical to production earlier this session) fed with the ACTUAL PRODUCTION BAKED COEFFICIENTS
(baked_personal2_coefficients.py) rather than a fresh refit - backtest_personal2.py's own series
are now self-extending (this session's data-staleness fix) and so already include this event's own
data, so a fresh refit on "all data except 2022" would leak the event's own shape into its own
retrospective coefficients. The baked coefficients were frozen well before this event and never
touched since, so this has zero leakage and is genuinely what the live system would have said.

NWS: a first version of this script claimed this was impossible - wrong, corrected directly by the
user ("you can't use the text product history for NWS?"). NOAA's live NWPS JSON API has no history
endpoint and this project's own HEFS PNG archive only keeps the 2 most recent per gauge, but NWS's
deterministic river forecast is ALSO published as a plain-text bulletin (product RVF, issued by the
Southeast River Forecast Center under Melbourne WFO's banner, AFOS PIL RVFMLB) - and the Iowa
Environmental Mesonet (IEM) archives every NWS text product indefinitely by PIL and date. See
fetch_rvf_history.py for the fetch/parse (confirmed correct against the bulletin's own raw text and
cross-validated against today's live reading before trusting it for history).

Same NWS Jesup-translation convention this project has always used for the deterministic path
(build_fan_chart_data.py): predict(harney_navd88, monroe_navd88) + a FLAT bias anchor (no decay -
bias-decay was a Personal-2.0-only fix, never applied to the NWS/Personal-1.0 translate path).
"""
import datetime
import backtest_personal2 as bt
import build_email_charts as bec
import data_store as ds
import fetch_rvf_history as rvf
from baked_personal2_coefficients import (
    WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM,
    WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY,
)

MAX_HORIZON_STEPS = 32
DAY1_STEPS = 4
BLEND_LOW, BLEND_HIGH = 0.1, 0.5
BIAS_HALF_LIFE_DAYS = 8.0
NWS_COLOR = bec.NWS_LINE
P2_COLOR = bec.P2_LINE
ACTUAL_COLOR = bec.NOW_LINE_COLOR  # colorblind-safe aqua (was dark red, indistinguishable from orange)

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def nearest_key(series, target):
    candidates = [d for d in series if abs((d - target).total_seconds()) <= 12 * 3600]
    if not candidates:
        raise ValueError(f'no data near {target}')
    return min(candidates, key=lambda d: abs((d - target).total_seconds()))

now_dt = max(d for d in bt.harney if d in bt.monroe)
print(f'"now" reference bin: {now_dt}')

def days_ahead(dt):
    return (dt - now_dt).total_seconds() / 86400.0

def p2_trajectory(issue_dt):
    """Full production regime-hybrid + bias-decayed Jesup trajectory from issue_dt, using the
    frozen baked coefficients - exactly what predict_jesup_personal2.py would have printed if run
    live at that exact moment."""
    storm = bt.is_storm_regime(issue_dt)
    bias = bt.live_bias(issue_dt)
    if bias is None:
        return None
    traj = []
    for k in range(1, MAX_HORIZON_STEPS + 1):
        h_ord = bt.predict_ahead(HARNEY_BETA_ORDINARY[k], bt.harney, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_H_ORDINARY[k])
        h_st = bt.predict_ahead(HARNEY_BETA_STORM[k], bt.harney, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_H_STORM[k])
        m_ord = bt.predict_ahead(MONROE_BETA_ORDINARY[k], bt.monroe, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_M_ORDINARY[k])
        m_st = bt.predict_ahead(MONROE_BETA_STORM[k], bt.monroe, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_M_STORM[k])
        if None in (h_ord, h_st, m_ord, m_st):
            continue
        if k <= DAY1_STEPS:
            blend = 1.0 if storm else 0.0
        else:
            h_now, m_now = bt.harney.get(issue_dt), bt.monroe.get(issue_dt)
            severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
            blend = 0.0 if severity <= BLEND_LOW else (
                1.0 if severity >= BLEND_HIGH else (severity - BLEND_LOW) / (BLEND_HIGH - BLEND_LOW))
        h = blend * h_st + (1 - blend) * h_ord
        m = blend * m_st + (1 - blend) * m_ord
        j = bt.jesup_translate(h, m) + decayed_bias(bias, k)
        traj.append((issue_dt + k * bt.STEP, j))
    return traj

def nws_trajectory(issuance):
    """issuance: one dict from fetch_rvf_history.fetch_window(). Pairs Harney/Monroe forecast
    points by matching timestamp (same local 7AM/1PM/7PM/1AM grid in both, so they align exactly),
    translates each pair through jesup_translate, anchored with a FLAT bias from this bulletin's
    own printed current readings - same convention build_fan_chart_data.py already uses for the
    live NWS path (no decay)."""
    if not issuance['harney'] or not issuance['monroe'] or not issuance['harney_now'] or not issuance['monroe_now']:
        return None
    h_now_dt, h_now_val = issuance['harney_now']
    m_now_dt, m_now_val = issuance['monroe_now']
    actual_now = bt.jesup_daily.get(h_now_dt.date())
    if actual_now is None:
        return None
    bias = actual_now - bt.jesup_translate(h_now_val, m_now_val)
    m_by_dt = dict(issuance['monroe'])
    traj = []
    for dt, h_val in issuance['harney']:
        if dt not in m_by_dt:
            continue
        j = bt.jesup_translate(h_val, m_by_dt[dt]) + bias
        traj.append((dt, j))
    return traj

# Real actual Jesup trajectory, full retrospective window.
WINDOW_DAYS = 24
WINDOW_START = now_dt - datetime.timedelta(days=WINDOW_DAYS)
actual_all = [(dt.replace(tzinfo=None) if dt.tzinfo else dt, v) for dt, v, est in ds.jesup_with_fallback()]
actual_pts_full = [{'days_ahead': days_ahead(dt), 'median': v} for dt, v in actual_all if dt >= WINDOW_START]

PEAK_DATE = datetime.date(2026, 11, 30)
ISSUE_CANDIDATES = [
    datetime.datetime(2026, 11, 16, 12, 0),
    datetime.datetime(2026, 11, 19, 12, 0),
    datetime.datetime(2026, 11, 22, 12, 0),
    datetime.datetime(2026, 11, 25, 12, 0),
    datetime.datetime(2026, 11, 28, 12, 0),
    datetime.datetime(2026, 12, 1, 12, 0),
    datetime.datetime(2026, 12, 4, 12, 0),
    datetime.datetime(2026, 12, 7, 12, 0),
]

def when_label(issue_dt):
    rel = (issue_dt.date() - PEAK_DATE).days
    return f'{abs(rel)}d before crest' if rel < 0 else (f'{rel}d after crest' if rel > 0 else 'day of crest')

print('Fetching NWS RVF text-product history (2026-11-15 through today)...')
rvf_issuances = rvf.fetch_window(datetime.date(2026, 11, 15), datetime.datetime.now().date())
print(f'  {len(rvf_issuances)} RVFMLB issuances fetched')

kept = []  # (cand, p2_entry_or_None, nws_entry_or_None) - one slot per candidate, in order, so
           # individual images and the consolidated overlay can never pair up the wrong dates
           # (an earlier version built two independently-filtered lists and zipped by position -
           # one missing NWS issuance silently shifted every later pairing by one slot, caught by
           # noticing the printed issuance dates didn't match the candidate being labeled).
for cand in ISSUE_CANDIDATES:
    when = when_label(cand)

    p2_entry = None
    try:
        p2_issue_dt = nearest_key(bt.harney, cand)
        traj = p2_trajectory(p2_issue_dt)
        if traj:
            pts = [{'days_ahead': days_ahead(dt), 'median': v} for dt, v in traj]
            p2_entry = (p2_issue_dt, f'P2.0, issued {p2_issue_dt.strftime("%b %d")} ({when})', pts)
    except ValueError:
        pass

    nws_entry = None
    # Nearest-in-time first, but SKIP an issuance that turns out to have no usable data (e.g. a
    # transmission with a missing site section) rather than giving up outright - several issuances
    # a day exist, so a bad pick shouldn't cost the whole date when a good one sits nearby.
    nearby = sorted((iss for iss in rvf_issuances if abs((iss['issued_utc'] - cand).total_seconds()) <= 18 * 3600),
                    key=lambda iss: abs((iss['issued_utc'] - cand).total_seconds()))
    for candidate_iss in nearby:
        traj = nws_trajectory(candidate_iss)
        if traj:
            pts = [{'days_ahead': days_ahead(dt), 'median': v} for dt, v in traj]
            nws_entry = (candidate_iss['issued_utc'], f'NWS, issued {candidate_iss["issued_utc"].strftime("%b %d")} ({when})', pts)
            print(f'  NWS trajectory for ~{cand.date()}: issuance {candidate_iss["issued_utc"]}, {len(pts)} points')
            break
    if nws_entry is None:
        print(f'  no usable NWS issuance found near {cand.date()} ({len(nearby)} candidates tried)')

    if p2_entry or nws_entry:
        kept.append((cand, p2_entry, nws_entry))

anchor_eastern = bec.to_eastern(now_dt)

import colorsys
def _ramp(k):
    return [tuple(round(c * 255) for c in colorsys.hsv_to_rgb(i / max(1, k), 0.75, 0.80)) for i in range(k)]
colors = _ramp(len(kept))

def _shade_ramp(base_rgb, n, light_v=0.95, dark_v=0.55, light_s_scale=0.55, dark_s_scale=1.0):
    """n shades of ONE hue, earliest issue date lightest/least-saturated through latest
    darkest/most-saturated - model identity (NWS vs. P2.0) is carried by hue FAMILY (this
    project's own established NWS_LINE blue / P2_LINE orange), issue date by shade within that
    family, so the two models read as genuinely distinct at a glance rather than relying on a
    dash pattern alone (per explicit user request after the first version's same-color solid-vs-
    dashed pairing wasn't a strong enough visual difference)."""
    r, g, b = (c / 255 for c in base_rgb)
    h, s, _ = colorsys.rgb_to_hsv(r, g, b)
    out = []
    for i in range(n):
        t = i / max(1, n - 1)
        vv = light_v + (dark_v - light_v) * t
        ss = min(1.0, s * (light_s_scale + (dark_s_scale - light_s_scale) * t))
        rr, gg, bb = colorsys.hsv_to_rgb(h, ss, vv)
        out.append(tuple(round(c * 255) for c in (rr, gg, bb)))
    return out

# One image per candidate date, in order - shows whichever of P2.0/NWS actually have a
# trajectory for that date (both, in most cases; see the printed skip notes above for the rest).
for i, (cand, p2_entry, nws_entry) in enumerate(kept, 1):
    when = when_label(cand)
    series = [{'points': actual_pts_full, 'line_color': ACTUAL_COLOR, 'label': 'Actual Jesup level'}]
    if nws_entry:
        series.append({'points': nws_entry[2], 'line_color': NWS_COLOR, 'label': nws_entry[1], 'anchor_dot': False})
    if p2_entry:
        series.append({'points': p2_entry[2], 'line_color': P2_COLOR, 'label': p2_entry[1], 'anchor_dot': False})
    out_path = f'retrospective_{i:02d}_{cand:%Y%m%d}.png'
    bec.draw_chart(out_path, f'2026 Thanksgiving ("Kyle") flood - forecasts issued ~{cand.strftime("%b %d")} ({when})',
                    series, anchor_eastern, show_now_line=True)
    print(f'wrote {out_path}')

# Consolidated: every P2.0 trajectory (solid, orange family) + every NWS trajectory (dashed, blue
# family), over the one real actual-data backbone - the single "overlapping prediction,
# consolidated" requested image. Model identity is carried by HUE FAMILY (this project's own
# established NWS_LINE blue / P2_LINE orange), not shared per-date color + dash alone - dashing is
# kept as a secondary, non-load-bearing cue, not the only thing separating the two models.
p2_shades = _shade_ramp(P2_COLOR, len(kept))
nws_shades = _shade_ramp(NWS_COLOR, len(kept))
consolidated = [{'points': actual_pts_full, 'line_color': ACTUAL_COLOR, 'label': 'Actual Jesup level'}]
# Per-model consolidated charts keep the date-rainbow ramp (single model per chart, so distinct
# hues per date reads cleanly without needing to also separate two models).
p2_consolidated = [{'points': actual_pts_full, 'line_color': ACTUAL_COLOR, 'label': 'Actual Jesup level'}]
nws_consolidated = [{'points': actual_pts_full, 'line_color': ACTUAL_COLOR, 'label': 'Actual Jesup level'}]
for (cand, p2_entry, nws_entry), color, p2_shade, nws_shade in zip(kept, colors, p2_shades, nws_shades):
    when = when_label(cand)
    if p2_entry:
        p2_consolidated.append({'points': p2_entry[2], 'line_color': color, 'label': f'P2.0 ~{cand.strftime("%b %d")} ({when})', 'anchor_dot': False})
        consolidated.append({'points': p2_entry[2], 'line_color': p2_shade, 'label': f'P2.0 ~{cand.strftime("%b %d")} ({when})', 'anchor_dot': False})
    if nws_entry:
        nws_consolidated.append({'points': nws_entry[2], 'line_color': color, 'label': f'NWS ~{cand.strftime("%b %d")} ({when})', 'anchor_dot': False})
        consolidated.append({'points': nws_entry[2], 'line_color': nws_shade, 'label': f'NWS ~{cand.strftime("%b %d")} ({when})', 'anchor_dot': False, 'dashed': True})
bec.draw_chart('retrospective_consolidated_both.png',
                '2026 "Kyle" flood: P2.0 (orange, solid) vs. NWS (blue, dashed)',
                consolidated, anchor_eastern, show_now_line=True)
print('wrote retrospective_consolidated_both.png')

bec.draw_chart('retrospective_consolidated_p2.png', '2026 Thanksgiving ("Kyle") flood - Personal 2.0 forecast history vs. reality',
                p2_consolidated, anchor_eastern, show_now_line=True)
print('wrote retrospective_consolidated_p2.png')

bec.draw_chart('retrospective_consolidated_nws.png', '2026 Thanksgiving ("Kyle") flood - NWS forecast history vs. reality',
                nws_consolidated, anchor_eastern, show_now_line=True)
print('wrote retrospective_consolidated_nws.png')

ACTUAL_PEAK = max(p['median'] for p in actual_pts_full)
print(f'\nActual peak in retrospective window: {ACTUAL_PEAK:.3f} ft')
print(f'{"issue date":<14}{"P2.0 pred peak":>16}{"P2.0 miss":>12}{"NWS pred peak":>16}{"NWS miss":>12}')
for cand, p2_entry, nws_entry in kept:
    when = when_label(cand)
    p2_peak = max(p['median'] for p in p2_entry[2]) if p2_entry else None
    nws_peak = max(p['median'] for p in nws_entry[2]) if nws_entry else None
    p2_str = f'{p2_peak:.3f}' if p2_peak is not None else 'n/a'
    nws_str = f'{nws_peak:.3f}' if nws_peak is not None else 'n/a'
    p2_miss = f'{(ACTUAL_PEAK - p2_peak)*12:+.1f}in' if p2_peak is not None else 'n/a'
    nws_miss = f'{(ACTUAL_PEAK - nws_peak)*12:+.1f}in' if nws_peak is not None else 'n/a'
    print(f'{cand.strftime("%b %d")+" ("+when+")":<14}{p2_str:>16}{p2_miss:>12}{nws_str:>16}{nws_miss:>12}')
