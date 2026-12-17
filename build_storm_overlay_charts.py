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
from build_jeffrey_predictor import ONSET_STATE_PATH, ONSET_STATE_MAX_GAP_DAYS

# Same path predict_jesup_personal2.py's own archiving writes to (see that file's
# _archive_trajectory()) - duplicated, not imported, per this project's small-independent-copy
# convention (that module does real network fetching at call time; importing it just for one path
# constant isn't worth the coupling).
P2_TRAJECTORY_ARCHIVE_PATH = os.path.join(ds.FORECAST_DIR, 'p2_trajectory_archive.json')

DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dashboard')
NWS_PNG = os.path.join(DASHBOARD_DIR, 'storm_overlay_nws.png')
WOOLEY_PNG = os.path.join(DASHBOARD_DIR, 'storm_overlay_wooley.png')
BOTH_PNG = os.path.join(DASHBOARD_DIR, 'storm_overlay_both.png')
ALL_PNGS = (NWS_PNG, WOOLEY_PNG, BOTH_PNG,
            os.path.join(DASHBOARD_DIR, 'storm_overlay_nws_dark.png'),
            os.path.join(DASHBOARD_DIR, 'storm_overlay_wooley_dark.png'),
            os.path.join(DASHBOARD_DIR, 'storm_overlay_both_dark.png'))

NWS_COLOR = bec.NWS_LINE
P2_COLOR = bec.P2_LINE
# Was dark red (191,42,42), which red-green colorblind readers can't tell from the orange Wooley
# lines (user-reported 2026-12-16). Now the validated aqua slot, same as build_correction_charts.py.
ACTUAL_COLOR = bec.NOW_LINE_COLOR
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

def _load_p2_trajectory_archive():
    try:
        return json.load(open(P2_TRAJECTORY_ARCHIVE_PATH))
    except FileNotFoundError:
        return {}

def select_archived_p2_issuances(archive, window_start, now_dt, cap):
    """Which archived issuances to overlay, and the real trajectory for each: every archive key
    inside [window_start, now_dt], thinned to at most `cap` by taking evenly-spaced entries from
    the ones that actually exist (always keeping the most recent) - NOT matched against the NWS
    cadence grid.

    Per explicit user correction: the Wooley model's "future" bump driven by a real, newly-updated
    rain forecast didn't show up anywhere in this chart's own historical lines, even for an
    issuance recent enough that its own ~8-day horizon should have reached far enough to see it
    coming. Root cause: the RETROSPECTIVE RECONSTRUCTION this replaced (predict_ahead() against
    backtest_personal2.py's own REAL/OBSERVED rain series) has no way to know what the live NOAA
    QPF forecast actually said at some past issue_dt for days that, as of TODAY, haven't happened
    yet - it silently treated those not-yet-real days as zero future rain, understating every
    historical line's own "future" portion rather than reproducing what that forecast actually
    said. Rather than archive the live QPF forecast too and hybrid-reconstruct from it (the fix
    first proposed), this instead archives the REAL, ALREADY-COMPUTED trajectory every live cycle
    produces (see predict_jesup_personal2.py's own _archive_trajectory()) and shows that directly -
    exact by construction, no reconstruction/leakage question possible, at the cost of only
    covering cycles from whenever this feature shipped onward (same forward-only limitation either
    fix would have had).

    An earlier version of this function instead nearest-matched archive entries against the same
    fixed-cadence candidate grid generated for the NWS overlay - that silently dropped any archived
    day that fell in a gap between grid points (e.g. a 3-day NWS cadence skipping right over a
    real, archived day in between), even though the archive itself had nothing wrong with it.
    Selecting directly from what the archive actually contains can't have that failure mode."""
    keys = sorted(datetime.datetime.fromisoformat(k) for k in archive)
    in_range = [dt for dt in keys if window_start <= dt <= now_dt]
    if len(in_range) > cap:
        step = len(in_range) / cap
        chosen = sorted({in_range[min(int(i * step), len(in_range) - 1)] for i in range(cap)} | {in_range[-1]})
    else:
        chosen = in_range
    return [(dt, [(datetime.datetime.fromisoformat(dt_str), v) for dt_str, v in archive[dt.isoformat()]])
            for dt in chosen]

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

    p2_archive = _load_p2_trajectory_archive()
    p2_entries = [(dt, [{'days_ahead': days_ahead(target_dt), 'median': v} for target_dt, v in traj])
                  for dt, traj in select_archived_p2_issuances(p2_archive, window_start, now_dt, MAX_OVERLAYS_PER_CHART)]

    nws_entries = []  # each: (issue_dt, points)
    for cand in issue_candidates:
        nearby = sorted((iss for iss in rvf_issuances if abs((iss['issued_utc'] - cand).total_seconds()) <= 18 * 3600),
                        key=lambda iss: abs((iss['issued_utc'] - cand).total_seconds()))
        for candidate_iss in nearby:
            traj = nws_trajectory(candidate_iss)
            if traj:
                pts = [{'days_ahead': days_ahead(dt), 'median': v} for dt, v in traj]
                nws_entries.append((candidate_iss['issued_utc'], pts))
                break

    # De-dup NWS by issuance timestamp (the "always include now" append above can coincide with an
    # on-grid candidate once the event is short) while keeping chronological order. p2_entries is
    # already unique/sorted by construction (select_archived_p2_issuances).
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
            combined.append({'points': pts, 'line_color': shade, 'anchor_dot': False,
                              'label': f'NWS, issued {dt.strftime("%b")} {dt.day}'})
        combined.append({'points': actual_pts, 'line_color': actual_color, 'label': 'Actual Jesup level'})
        return nws_s, p2_s, combined

    nws_series, p2_series, combined_series = _build(ACTUAL_COLOR, p2_shades, nws_shades)
    nws_series_dark, p2_series_dark, combined_series_dark = _build(
        bec.DARK_NOW_LINE_COLOR, p2_shades_dark, nws_shades_dark)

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

    # Combined: model identity carried entirely by HUE FAMILY (established NWS_LINE blue / P2_LINE
    # orange), issue date by shade within that family - per explicit user feedback, the color
    # distinction alone is sufficient, so NWS is solid rather than dashed (an earlier version used
    # dashing as a secondary cue).
    # Color/dash key left OUT of the title (it's in the legend's own per-line labels already) -
    # the full explanatory title overflowed draw_chart's canvas (no title wrapping/truncation
    # exists there) and got clipped on the right edge.
    title = f'Both models vs. reality - {title_suffix}'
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
