"""Ongoing (not one-off) version of what build_2026_retrospective.py proved out by hand: for
WHATEVER flood event is currently active, show the real Jesup trajectory for the event's full
span so far, with every forecast either model has issued along the way overlaid on top - one
image for NWS, one for the Wooley model, and one combined image with both. Regenerated every
cycle alongside the other charts; per explicit user request ("below nws show reality for the
entirety of the current storm and overlay each nws prediction to date / below Wooley model do the
same / below both please show a single unified graph").

"Currently active" and "when did this event start" both reuse build_jeffrey_predictor.py's own
onset detection rather than re-implementing flood detection a second way: that script already
runs every cycle (earlier in email_social_card.py's STEPS, so its state file is always fresh by
the time this runs) and already solved the real onset-instability bug (see its own
get_stable_onset docstring) that this feature would otherwise be just as exposed to - re-deriving
onset here independently could drift from Jeffrey's own notion of "this event started on X" and
make the two features tell visibly different stories about the same event.

Usage: python build_storm_overlay_charts.py (no args; reads build_jeffrey_predictor's persisted
onset state, data_store's cached Jesup/Harney/Monroe series, and fetch_rvf_history's NWS text-
product archive; writes storm_overlay_nws.png / storm_overlay_wooley.png / storm_overlay_both.png
to the dashboard checkout - or deletes them if no event is currently active)
"""
import colorsys
import datetime
import json
import os

import backtest_personal2 as bt
import build_email_charts as bec
import data_store as ds
import fetch_rvf_history as rvf
from baked_personal2_coefficients import (
    WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM,
    WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY,
)
from build_jeffrey_predictor import ONSET_STATE_PATH, ONSET_STATE_MAX_GAP_DAYS

DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dashboard')
NWS_PNG = os.path.join(DASHBOARD_DIR, 'storm_overlay_nws.png')
WOOLEY_PNG = os.path.join(DASHBOARD_DIR, 'storm_overlay_wooley.png')
BOTH_PNG = os.path.join(DASHBOARD_DIR, 'storm_overlay_both.png')
ALL_PNGS = (NWS_PNG, WOOLEY_PNG, BOTH_PNG,
            os.path.join(DASHBOARD_DIR, 'storm_overlay_nws_dark.png'),
            os.path.join(DASHBOARD_DIR, 'storm_overlay_wooley_dark.png'),
            os.path.join(DASHBOARD_DIR, 'storm_overlay_both_dark.png'))

MAX_HORIZON_STEPS = 32
DAY1_STEPS = 4
BLEND_LOW, BLEND_HIGH = 0.1, 0.5
BIAS_HALF_LIFE_DAYS = 8.0
NWS_COLOR = bec.NWS_LINE
P2_COLOR = bec.P2_LINE
ACTUAL_COLOR = (191, 42, 42)  # same "actual" red build_correction_charts.py's own charts use
MAX_OVERLAYS_PER_CHART = 10   # caps clutter on a long-running event by widening the cadence below,
                              # rather than ever-increasing how many lines get drawn

def _current_event_onset():
    """Today's event onset per build_jeffrey_predictor.py's own persisted state, or None if that
    script didn't consider a flood active as of its last run this cycle (stale/missing state -
    same staleness test as get_stable_onset's own, so "active" means the same thing in both
    features)."""
    try:
        state = json.load(open(ONSET_STATE_PATH))
    except FileNotFoundError:
        return None
    last_seen = datetime.date.fromisoformat(state['last_seen'])
    today = datetime.datetime.now(datetime.timezone.utc).date()
    if (today - last_seen).days > ONSET_STATE_MAX_GAP_DAYS:
        return None
    return datetime.date.fromisoformat(state['onset'])

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def nearest_key(series, target):
    candidates = [d for d in series if abs((d - target).total_seconds()) <= 12 * 3600]
    if not candidates:
        raise ValueError(f'no data near {target}')
    return min(candidates, key=lambda d: abs((d - target).total_seconds()))

def p2_trajectory(issue_dt):
    """Full production regime-hybrid + bias-decayed Jesup trajectory from issue_dt, using the
    frozen baked coefficients - exactly what predict_jesup_personal2.py would have printed if run
    live at that exact moment. Identical to build_2026_retrospective.py's own version (see that
    script for the full reasoning on why the FROZEN baked coefficients are what make this
    leakage-free)."""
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
    """issuance: one dict from fetch_rvf_history.fetch_window(). Identical to
    build_2026_retrospective.py's own version - see that script for why the bias anchor here is
    FLAT (no decay), matching the live NWS path's own convention."""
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

def _shade_ramp(base_rgb, n, light_v=0.95, dark_v=0.55, light_s_scale=0.55, dark_s_scale=1.0):
    """n shades of ONE hue, earliest issue date lightest/least-saturated through latest
    darkest/most-saturated - same convention (and same reasoning) as
    build_2026_retrospective.py's own _shade_ramp."""
    if n <= 1:
        return [base_rgb] * n
    r, g, b = (c / 255 for c in base_rgb)
    h, s, _ = colorsys.rgb_to_hsv(r, g, b)
    out = []
    for i in range(n):
        t = i / (n - 1)
        vv = light_v + (dark_v - light_v) * t
        ss = min(1.0, s * (light_s_scale + (dark_s_scale - light_s_scale) * t))
        rr, gg, bb = colorsys.hsv_to_rgb(h, ss, vv)
        out.append(tuple(round(c * 255) for c in (rr, gg, bb)))
    return out

def main():
    onset = _current_event_onset()
    if onset is None:
        print('No flood event currently active (per build_jeffrey_predictor\'s own onset state) - '
              'skipping storm overlay charts this cycle.')
        for path in ALL_PNGS:
            if os.path.exists(path):
                os.remove(path)
                print(f'  removed stale {os.path.basename(path)}')
        return

    now_dt = max(d for d in bt.harney if d in bt.monroe)
    today = now_dt.date()
    event_days = max(1, (today - onset).days)
    print(f'Event onset: {onset.isoformat()} ({event_days} days ago)')

    def days_ahead(dt):
        return (dt - now_dt).total_seconds() / 86400.0

    actual_all = [(dt.replace(tzinfo=None) if dt.tzinfo else dt, v) for dt, v, _ in ds.jesup_with_fallback()]
    window_start = datetime.datetime.combine(onset, datetime.time())
    actual_pts = [{'days_ahead': days_ahead(dt), 'median': v} for dt, v in actual_all if dt >= window_start]
    if len(actual_pts) < 2:
        print('Not enough real Jesup data since onset to build an overlay chart - skipping this cycle.')
        for path in ALL_PNGS:
            if os.path.exists(path):
                os.remove(path)
        return

    # Every 3 days from onset through today, same cadence build_2026_retrospective.py validated by
    # hand - but widened automatically on a long-running event so the chart never accumulates more
    # than MAX_OVERLAYS_PER_CHART lines regardless of how many weeks it runs.
    cadence_days = max(3, -(-event_days // MAX_OVERLAYS_PER_CHART))  # ceil(event_days / cap), floored at 3
    issue_candidates = [datetime.datetime.combine(onset, datetime.time(12, 0)) + datetime.timedelta(days=d)
                         for d in range(0, event_days + 1, cadence_days)]
    if issue_candidates[-1] < now_dt - datetime.timedelta(hours=18):
        issue_candidates.append(now_dt)  # always include the most recent forecast, even off-grid

    print(f'Fetching NWS RVF text-product history ({(onset - datetime.timedelta(days=1)).isoformat()} '
          f'through today)...')
    rvf_issuances = rvf.fetch_window(onset - datetime.timedelta(days=1), today)
    print(f'  {len(rvf_issuances)} RVFMLB issuances fetched')

    p2_entries, nws_entries = [], []  # each: (issue_dt, points)
    for cand in issue_candidates:
        try:
            p2_issue_dt = nearest_key(bt.harney, cand)
            traj = p2_trajectory(p2_issue_dt)
            if traj:
                pts = [{'days_ahead': days_ahead(dt), 'median': v} for dt, v in traj]
                p2_entries.append((p2_issue_dt, pts))
        except ValueError:
            pass

        nearby = sorted((iss for iss in rvf_issuances if abs((iss['issued_utc'] - cand).total_seconds()) <= 18 * 3600),
                        key=lambda iss: abs((iss['issued_utc'] - cand).total_seconds()))
        for candidate_iss in nearby:
            traj = nws_trajectory(candidate_iss)
            if traj:
                pts = [{'days_ahead': days_ahead(dt), 'median': v} for dt, v in traj]
                nws_entries.append((candidate_iss['issued_utc'], pts))
                break

    # De-dup by issuance timestamp (the "always include now" append above can coincide with an
    # on-grid candidate once the event is short) while keeping chronological order.
    p2_entries = sorted({dt: pts for dt, pts in p2_entries}.items())
    nws_entries = sorted({dt: pts for dt, pts in nws_entries}.items())

    if not p2_entries and not nws_entries:
        print('No usable NWS or Wooley-model forecast history found for this event - skipping.')
        for path in ALL_PNGS:
            if os.path.exists(path):
                os.remove(path)
        return

    anchor_eastern = bec.to_eastern(now_dt)
    title_suffix = f'event beginning {onset.strftime("%b")} {onset.day}, {onset.year}'

    # Two separate shade ramps, not one reused across both renders: _shade_ramp's LIGHT-mode range
    # runs lightness down toward 0.55 for the most recent issuance (reads fine on a white/pale
    # page), which would be too dark to read clearly against draw_chart's own dark-mode background
    # - draw_chart(dark=True)'s generic color remap (_DARK_REMAP) only catches a fixed, finite set
    # of known colors, not an arbitrarily-sized, dynamically-generated ramp like this one, so this
    # file has to compute its own dark-appropriate ramp rather than relying on that generic path.
    p2_shades = _shade_ramp(P2_COLOR, len(p2_entries))
    nws_shades = _shade_ramp(NWS_COLOR, len(nws_entries))
    p2_shades_dark = _shade_ramp(P2_COLOR, len(p2_entries), dark_v=0.78, light_s_scale=0.7)
    nws_shades_dark = _shade_ramp(NWS_COLOR, len(nws_entries), dark_v=0.78, light_s_scale=0.7)

    # Actual drawn LAST in each series list, not first - per explicit user report, draw_chart draws
    # series in list order (later ones painting over earlier ones wherever they overlap), so with
    # actual first, every forecast-history line drawn afterward could bury it right where it
    # matters most: near "now," where every issuance's own trailing portion converges tightly
    # together. Drawing it last keeps reality visible on top regardless of how many overlaid
    # forecasts crowd around it there.
    def _build(actual_color, p2_shade_list, nws_shade_list):
        nws_s = []
        for (dt, pts), shade in zip(nws_entries, nws_shade_list):
            nws_s.append({'points': pts, 'line_color': shade, 'anchor_dot': False,
                           'label': f'NWS, issued {dt.strftime("%b")} {dt.day}'})
        nws_s.append({'points': actual_pts, 'line_color': actual_color, 'label': 'Actual Jesup level'})
        p2_s = []
        for (dt, pts), shade in zip(p2_entries, p2_shade_list):
            p2_s.append({'points': pts, 'line_color': shade, 'anchor_dot': False,
                         'label': f'Wooley model, issued {dt.strftime("%b")} {dt.day}'})
        p2_s.append({'points': actual_pts, 'line_color': actual_color, 'label': 'Actual Jesup level'})
        combined = []
        for (dt, pts), shade in zip(p2_entries, p2_shade_list):
            combined.append({'points': pts, 'line_color': shade, 'anchor_dot': False,
                              'label': f'Wooley model, issued {dt.strftime("%b")} {dt.day}'})
        for (dt, pts), shade in zip(nws_entries, nws_shade_list):
            combined.append({'points': pts, 'line_color': shade, 'anchor_dot': False, 'dashed': True,
                              'label': f'NWS, issued {dt.strftime("%b")} {dt.day}'})
        combined.append({'points': actual_pts, 'line_color': actual_color, 'label': 'Actual Jesup level'})
        return nws_s, p2_s, combined

    nws_series, p2_series, combined_series = _build(ACTUAL_COLOR, p2_shades, nws_shades)
    nws_series_dark, p2_series_dark, combined_series_dark = _build(
        bec.DARK_ACTUAL_COLOR, p2_shades_dark, nws_shades_dark)

    if nws_entries:
        bec.draw_chart(NWS_PNG, f'NWS forecast history vs. reality - {title_suffix}', nws_series,
                        anchor_eastern, show_now_line=True)
        bec.draw_chart(os.path.join(DASHBOARD_DIR, 'storm_overlay_nws_dark.png'),
                        f'NWS forecast history vs. reality - {title_suffix}', nws_series_dark,
                        anchor_eastern, show_now_line=True, dark=True)
        print(f'wrote {os.path.basename(NWS_PNG)} ({len(nws_entries)} NWS issuances overlaid)')
    else:
        for path in (NWS_PNG, os.path.join(DASHBOARD_DIR, 'storm_overlay_nws_dark.png')):
            if os.path.exists(path):
                os.remove(path)

    if p2_entries:
        bec.draw_chart(WOOLEY_PNG, f'Wooley model forecast history vs. reality - {title_suffix}', p2_series,
                        anchor_eastern, show_now_line=True)
        bec.draw_chart(os.path.join(DASHBOARD_DIR, 'storm_overlay_wooley_dark.png'),
                        f'Wooley model forecast history vs. reality - {title_suffix}', p2_series_dark,
                        anchor_eastern, show_now_line=True, dark=True)
        print(f'wrote {os.path.basename(WOOLEY_PNG)} ({len(p2_entries)} Wooley-model issuances overlaid)')
    else:
        for path in (WOOLEY_PNG, os.path.join(DASHBOARD_DIR, 'storm_overlay_wooley_dark.png')):
            if os.path.exists(path):
                os.remove(path)

    # Combined: model identity carried by HUE FAMILY (established NWS_LINE blue / P2_LINE orange),
    # issue date by shade within that family, dashing on NWS as a secondary non-load-bearing cue -
    # same convention build_2026_retrospective.py's own consolidated_both.png validated by hand.
    title = f'Both models vs. reality (orange solid = Wooley model, blue dashed = NWS) - {title_suffix}'
    bec.draw_chart(BOTH_PNG, title, combined_series, anchor_eastern, show_now_line=True)
    bec.draw_chart(os.path.join(DASHBOARD_DIR, 'storm_overlay_both_dark.png'), title, combined_series_dark,
                    anchor_eastern, show_now_line=True, dark=True)
    print(f'wrote {os.path.basename(BOTH_PNG)}')

if __name__ == '__main__':
    # Fails SOFTLY, same convention as build_jeffrey_predictor.py: a nice-to-have cross-check
    # chart, not core forecast data - a real failure here should cost this one feature, not the
    # whole scheduled email.
    try:
        main()
    except Exception as e:
        import logging
        logging.exception(f'build_storm_overlay_charts failed: {e}')
