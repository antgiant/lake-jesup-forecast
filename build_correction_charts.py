"""Builds three charts for the scheduled email - Harney, Monroe, and Wooley model's own Jesup-level
trajectory - each showing the PREVIOUS forecast cycle's trajectory, real observed data since then,
and the BRAND-NEW forecast - so at a glance you can see where the forecast was right/wrong last
cycle and how the new cycle corrected for it (exactly the kind of diff this project's own
investigations have been doing by hand - see AGENTS.md's "two extra inches" / Harney revision
write-ups). The Harney/Monroe charts compare NWS's own raw gauge forecasts and prefer overlaying
real data directly onto NOAA's own archived HEFS chart PNG; the Wooley model chart has no such real
PNG to overlay (it's this project's own model, not NWS's) so it's always the hand-drawn
reconstruction. Unlike the gauge charts (personal-only, since they're embedded with property
marker lines), the Wooley model chart goes in BOTH email variants.

Reads the new forecast from fan_chart_data.json (already fetched fresh by build_fan_chart_data.py,
which must run first in the pipeline) rather than re-fetching NWS - one less live call. The
PREVIOUS forecast is this script's own persisted state (nws_forecast_history.json for Harney/
Monroe, p2_forecast_history.json for Wooley model, keyed off its own 6-hourly reference bin rather
than NWS's issuance) - the only state kept across runs; everything else in this project's live
scripts refetches fresh every time. On the very first run (no history yet) for either, there's
nothing to compare against - it just saves the current forecast as the baseline and skips that
chart, same as "no new forecast issuance" elsewhere in this project being a quiet no-op, not an
error.

Usage: python build_correction_charts.py (no args; reads fan_chart_data.json, writes
harney_correction.png / monroe_correction.png / personal2_correction.png + updates
nws_forecast_history.json / p2_forecast_history.json)
"""
import json, datetime, os

# This step's input/output all live in the sibling dashboard/ checkout, not this forecast/ repo -
# anchored to this script's own location.
DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dashboard')
from PIL import Image, ImageDraw
import predict_jesup_crest as p
import build_email_charts as bec
import hefs_parse
import data_store as ds

HISTORY_PATH = os.path.join(ds.FORECAST_DIR, 'nws_forecast_history.json')
OVERLAY_LOOKBACK = datetime.timedelta(days=4)  # see render_png_overlay call sites in main()
GAUGES = {'harney': ('GENF1', '02234000', p.HARNEY_NAVD88_OFFSET),
          'monroe': ('SNFF1', '02234500', p.MONROE_NAVD88_OFFSET)}

# Beyond this, a saved "previous" cycle is too old to meaningfully compare against - NWS issues
# every 6-12h and Wooley model every 6h, so a gap this large almost certainly means the scheduled
# task was dormant for a long stretch (one storm's forecasts fully expired, then a new one arrived
# much later - see email_social_card.py's active/dormant polling). Comparing against it would mean
# fetching actual data across that whole gap - empirically, USGS's IV service (fetch_actual_series)
# took 6.8s/10.0s/13.5s for 7/30/90-day requests, but did NOT complete OR raise within its own 25s
# urlopen timeout for a 180-day request (still running past 5 minutes before being killed) - its
# `timeout` kwarg only bounds gaps between individual socket reads, not total transfer time, so a
# slow trickling response evades it entirely. That would stall this entire pipeline step (which
# runs before several others in email_social_card.py) for minutes, not just produce an ugly chart.
# Treating a too-old previous cycle exactly like "no history yet" (reseed now, skip that one chart
# this cycle) avoids the stall AND fixes a related bug: if the comparison had instead raised
# partway through (a timeout, an oversized fetch), save_history()/save_p2_history() never runs -
# so the SAME ancient reference gets retried forever, with the gap only growing larger on every
# subsequent attempt, never recovering on its own. SJRWMD's Jesup telemetry (Wooley model's actual
# data) doesn't have this problem - its chunk size covers ~2.85 years each - but the cap still
# applies there too, since a multi-month "previous vs actual" chart would be pointless either way.
MAX_GAP = datetime.timedelta(days=14)

def parse_dt(s):
    return datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))

def _compact_time(dt):
    h = dt.hour
    ampm = 'pm' if h >= 12 else 'am'
    h = h % 12
    if h == 0: h = 12
    return f'{h} {ampm}' if dt.minute == 0 else f'{h}:{dt.minute:02d} {ampm}'

def fmt_date_short(iso_utc):
    """'Nov 23, 8:30 pm' - same convention as email_social_card.py's own fmt_date_short, kept as
    a small local copy (this project's established pattern - see to_eastern duplicated across
    several files already) rather than importing from the script that calls this one."""
    dt = bec.to_eastern(parse_dt(iso_utc))
    return f"{dt.strftime('%b')} {dt.day}, {_compact_time(dt)}"

def fetch_actual_series(site, navd88_offset, start_dt):
    """Real USGS instantaneous readings from start_dt (the PREVIOUS forecast's own issuance -
    the earliest point this chart needs to cover) through now - now via data_store's cached
    Harney/Monroe series (previously its own independent, uncached USGS iv fetch)."""
    if site == '02234000':
        series = ds.harney_series(navd88=False)
    elif site == '02234500':
        series = ds.monroe_series(navd88=False)
    else:
        raise ValueError(f'unsupported site {site}')
    return [(t, v - navd88_offset) for t, v in series if t >= start_dt]

# archive_path/archive_current_png/prune_archive are now thin wrappers around data_store's HEFS
# cache (ds.hefs_png_path/hefs_png_bytes/prune_hefs_archive) - previously an independent download
# of the same PNG build_fan_chart_data.py also fetches for the same issuance, up to 3x per cycle.
archive_path = ds.hefs_png_path

def archive_current_png(lid, issued_iso):
    """Ensures this exact issuance's HEFS PNG is cached on disk (downloading it if build_fan_chart_
    data.py hasn't already this cycle) - this is what lets a FUTURE cycle overlay real data
    directly onto NOAA's own drawn chart for what is, by then, the "previous" cycle, instead of
    only ever a hand-drawn reconstruction (see render_png_overlay). Never raises - a failed
    archive attempt just means this cycle falls back to the generated chart next time, same as if
    it were never available."""
    try:
        ds.hefs_png_bytes(lid, issued_iso)
    except Exception as e:
        print(f'  could not archive {lid} HEFS chart this cycle ({e}) - will fall back to the generated chart')
        return None
    return ds.hefs_png_path(lid, issued_iso)

def prune_archive(lid, keep_isos):
    ds.prune_hefs_archive(lid, keep_isos)

def render_png_overlay(label, out_path, issued_iso, archived_png_path, actual_navd88_series):
    """Overlays REAL actual data (NAVD88 - same as the chart; see hefs_parse.py's module docstring
    for how that was confirmed - a previous wrong "native datum" assumption here caused a real,
    visible ~1.3-1.6 ft offset between this overlay and NOAA's own forecast line), and only the
    real actual data,
    directly onto the REAL, archived NOAA HEFS chart PNG for this cycle - by explicit user
    direction: no reconstructed/recomputed forecast line drawn on top of it, and no swapping to a
    different, hand-drawn chart style under any circumstance. If this function can't place the
    real data correctly on the real PNG, it returns False and draws nothing - it does not draw a
    substitute.

    Calibrated the same way hefs_parse.py's other consumers are (pixel math off the gauge's own
    flood-category lines and Observed/Days1-3/Days4-10 background shading), with the x-axis
    anchored on the chart's own printed runtime caption (hefs_parse.read_model_runtime) rather than
    the assumed issued_iso whenever OCR is available - this is the fix for the real/NWS-real
    misalignment this project found and chased down: the HEFS chart's own generation time doesn't
    always match the deterministic forecast's issuedTime (off by ~9 hours to 4 days at different
    points checked), which silently shifted every pixel this overlay placed.

    Returns False (never raises past this function - caller falls back to the generated chart) if
    fewer than 2 actual points land inside the chart's own plotted area."""
    lid, site, navd88_offset = GAUGES[label]
    cats = hefs_parse.fetch_flood_categories(lid)
    png_bytes = open(archived_png_path, 'rb').read()
    w, h, px = hefs_parse.decode_png(png_bytes)
    y_to_val = hefs_parse._calibrate_y(px, cats)

    # Prefer the chart's own printed "Model runtime" caption (real OCR) over the assumed issued_iso
    # to anchor the x-axis - this is exactly the fix for the real/NWS-real misalignment this project
    # found: the HEFS chart's own generation time can differ from the deterministic forecast's
    # issuedTime by ~9 hours to 4 days, which silently shifts every pixel this overlay places. Falls
    # back to issued_iso (the old behavior) only when OCR itself isn't available or fails.
    try:
        anchor_time = hefs_parse.read_model_runtime(px)
    except hefs_parse.ParseError as e:
        print(f'  could not read {label} HEFS chart\'s own runtime caption ({e}) - anchoring on the assumed issuance instead')
        anchor_time = parse_dt(issued_iso)
    x_to_date, x0, x1 = hefs_parse._calibrate_x(px, anchor_time)
    y0, y1 = hefs_parse._find_plot_y_bounds(px, x0, x1)

    # Invert both (affine) pixel<->value/date mappings using two probe points each - hefs_parse
    # only ever needs the forward direction (pixel -> value/date) for parsing; this needs the
    # reverse to place real data points at the right pixel.
    y_a, y_b = 100, 500
    v_a, v_b = y_to_val(y_a), y_to_val(y_b)
    def val_to_y(v):
        return y_a + (v - v_a) * (y_b - y_a) / (v_b - v_a)
    d_a, d_b = x_to_date(0), x_to_date(1000)
    days_per_px = (d_b - d_a).total_seconds() / 86400.0 / 1000.0
    def date_to_x(dt):
        return (dt - d_a).total_seconds() / 86400.0 / days_per_px

    pts_px = [(date_to_x(dt), val_to_y(val)) for dt, val in actual_navd88_series]
    # Clip to the plot box itself (x0/x1 from _calibrate_x, y0/y1 from _find_plot_y_bounds), NOT
    # just the full image bounds (0, w-1)/(0, h-1) - the old bound let any actual-data point whose
    # date fell before the chart's own displayed "Observed" window (always true for the first few
    # points, since fetch_actual_series deliberately starts OVERLAY_LOOKBACK before the stored
    # issuance to avoid a gap - see that constant's comment) get drawn into the left margin outside
    # the axes entirely, overlapping the y-axis tick labels - a real, visible misalignment a user
    # caught (reported as "completely misaligned"), distinct from the runtime-caption anchor bug
    # above (both can affect the same chart independently).
    pts_px = [(x, y) for x, y in pts_px if x0 <= x <= x1 and y0 <= y <= y1]
    if len(pts_px) < 2:
        return False

    img = Image.open(archived_png_path).convert('RGB')
    d = ImageDraw.Draw(img)
    d.line(pts_px, fill=(255, 255, 255), width=9, joint='curve')  # white halo for contrast
    d.line(pts_px, fill=(0, 170, 0), width=5, joint='curve')
    lx, ly = pts_px[-1]
    d.ellipse([lx - 6, ly - 6, lx + 6, ly + 6], fill=(0, 170, 0), outline=(255, 255, 255), width=2)
    tag = f'Actual {label.capitalize()} since {fmt_date_short(anchor_time.isoformat())} (real USGS gauge data)'
    tw = d.textbbox((0, 0), tag)[2]
    d.rectangle([20, h - 40, 20 + tw + 44, h - 14], fill=(255, 255, 255), outline=(0, 0, 0))
    d.line([(28, h - 27), (58, h - 27)], fill=(0, 170, 0), width=5)
    d.text((64, h - 33), tag, fill=(0, 0, 0))
    img.save(out_path)
    return True

def fetch_gauge_hefs(label, issued_iso):
    """This gauge's own HEFS ensemble chart (raw pixel-column points, native datum), for the
    given issuance (an ISO string - the SAME exact string build_fan_chart_data.py uses for this
    issuance, so the two share one cached fetch instead of each downloading/parsing separately) -
    same source predict_jesup_crest.py/build_fan_chart_data.py use for Jesup's band, but kept
    un-combined here (these charts compare NWS's raw Harney/Monroe forecasts directly, not the
    Jesup translation). Validated against a live reading (check_matches_reality), same as every
    other HEFS consumer in this project. Returns None (with a printed note, never a silent wrong
    band) if the chart can't be parsed or doesn't match reality."""
    lid, site, navd88_offset = GAUGES[label]
    try:
        pts = ds.hefs_points(lid, issued_iso)
        # NAVD88 (not native) - same as the chart; see hefs_parse.py's module docstring.
        live_series = ds.harney_series(navd88=True) if site == '02234000' else ds.monroe_series(navd88=True)
        hefs_parse.check_matches_reality(pts, datetime.datetime.now(datetime.timezone.utc), live_series[-1][1])
    except hefs_parse.ParseError as e:
        print(f'  {label} HEFS band unavailable this cycle ({e}) - that series will show as a plain line')
        return None
    return pts

def band_at(hefs_pts, iso_date, value):
    """Interpolates HEFS's band WIDTH at iso_date and re-centers it on `value` (NWS's own
    deterministic forecast, NAVD88) rather than using HEFS's raw p05/median/p95 directly -
    HEFS's own median diverges smoothly from the deterministic forecast's at longer lead times
    (documented elsewhere in this project; not a bug), so plotting HEFS's raw percentiles around
    a DIFFERENT central line would let the deterministic line drift outside its own "uncertainty"
    band, which would look broken even though nothing is actually wrong. Same width-only
    recentering build_fan_chart_data.py already does for the Jesup chart's band, just without that
    script's extra translation-RMSE quadrature term, since there's no translation step here - this
    is the gauge's own raw forecast uncertainty, nothing else combined in.

    Returns (None, None) if hefs_pts is None (fetch/validation failed) or iso_date falls outside
    the chart's own range (e.g. a forecast point beyond HEFS's ~10-day horizon - shouldn't
    normally happen given the ~5-day deterministic horizon, but handled the same quiet-skip way
    build_fan_chart_data.py already treats an out-of-range HEFS lookup)."""
    if hefs_pts is None:
        return None, None
    try:
        p05, med, p95 = hefs_parse.interp_hefs(hefs_pts, parse_dt(iso_date))
    except hefs_parse.ParseError:
        return None, None
    sigma_lo, sigma_hi = med - p05, p95 - med  # offset-invariant (differences of same-datum values)
    return round(value - sigma_lo, 3), round(value + sigma_hi, 3)

def load_history():
    try:
        return json.load(open(HISTORY_PATH))
    except FileNotFoundError:
        return None

def save_history(harney_points, monroe_points, issued_h, issued_m):
    """harney_points/monroe_points: lists of {'date', 'value', 'p05'?, 'p95'?} - p05/p95 omitted
    (not just None) when no HEFS band was available this cycle, so next cycle's band_pts
    filtering (draw_chart's own `'p05' in p`) naturally treats it as a plain line."""
    json.dump({
        'harney': {'issued': issued_h, 'points': harney_points},
        'monroe': {'issued': issued_m, 'points': monroe_points},
    }, open(HISTORY_PATH, 'w'), indent=1)

def build_chart(label, out_path, prev_issued, prev_points, new_issued, new_points, actual_series,
                 new_line_color=None, title_label=None):
    if not prev_points or not new_points:
        print(f'  skipping {label} chart - empty forecast series')
        return False
    common_anchor = parse_dt(prev_issued)

    def days_ahead(dt):
        return (dt - common_anchor).total_seconds() / 86400.0

    def to_series_point(pt):
        row = {'days_ahead': days_ahead(parse_dt(pt['date'])), 'median': pt['value']}
        if 'p05' in pt and pt['p05'] is not None:
            row['p05'], row['p95'] = pt['p05'], pt['p95']
        return row

    prev_series = [to_series_point(pt) for pt in prev_points]
    new_series = [to_series_point(pt) for pt in new_points]
    actual_pts = [{'days_ahead': days_ahead(dt), 'median': v} for dt, v in actual_series]
    if not actual_pts:
        print(f'  skipping {label} chart - no actual data available since {prev_issued}')
        return False

    anchor_eastern = bec.to_eastern(common_anchor)
    # Actual drawn LAST, not between the two forecast lines - per explicit user report, draw_chart
    # draws series in list order (later ones painting over earlier ones wherever they overlap), so
    # with actual in the middle, the new-forecast line drawn after it could bury the thin actual
    # line right where it matters most: near "now," where previous/actual/new all converge tightly
    # together. Drawing it last keeps reality visible on top regardless of how much the forecast
    # lines crowd around it there.
    series = [
        {'points': prev_series, 'line_color': (150, 150, 150), 'band': True,
         'label': f'Previous forecast (issued {fmt_date_short(prev_issued)})'},
        {'points': new_series, 'line_color': new_line_color or bec.NWS_LINE, 'band': True,
         'label': f'New forecast (issued {fmt_date_short(new_issued)})'},
        # Was a bespoke dark red (191,42,42) - never run through the dataviz skill's validator and,
        # on the Wooley model chart, sat right next to P2_LINE orange: red and orange collapse together
        # for red-green colorblind readers (user-reported, 2026-12-16). bec.NOW_LINE_COLOR is slot 3
        # (aqua) of the validated default palette - part of the documented "first three slots
        # validate all-pairs in both light/dark modes" subset alongside NWS_LINE (slot 1, blue) and
        # P2_LINE (slot 2, orange), the only two other colors that ever appear on this chart family.
        {'points': actual_pts, 'line_color': bec.NOW_LINE_COLOR, 'label': 'Actual (real USGS gauge data)'},
    ]
    bec.draw_chart_both(out_path, f'{title_label or label.capitalize()}: previous forecast vs. actual vs. new forecast',
                   series, anchor_eastern)
    return True

def build_new_points(label, nws_pts, issued_time):
    """nws_pts: fan_chart_data.json's 'nws'-source points (already NAVD88, already fetched by
    build_fan_chart_data.py - no extra NWS call needed). Attaches this cycle's own HEFS band
    (interpolated onto these exact validTimes) per point, when available."""
    hefs_pts = fetch_gauge_hefs(label, issued_time)
    out = []
    for pt in nws_pts:
        row = {'date': pt['date'], 'value': pt[label]}
        p05, p95 = band_at(hefs_pts, pt['date'], pt[label])
        if p05 is not None:
            row['p05'], row['p95'] = p05, p95
        out.append(row)
    return out

def ensure_band(label, points, issued_time):
    """Backfills HEFS bands onto a saved points list that predates band-persistence (a one-time
    gap for whichever cycle was already saved before this feature existed) - a no-op, no extra
    fetch, once every point already has one (every cycle from here on, since build_new_points
    always attaches a band when building what gets saved)."""
    if all('p05' in pt for pt in points):
        return points
    hefs_pts = fetch_gauge_hefs(label, issued_time)
    out = []
    for pt in points:
        row = dict(pt)
        if 'p05' not in row:
            p05, p95 = band_at(hefs_pts, pt['date'], pt['value'])
            if p05 is not None:
                row['p05'], row['p95'] = p05, p95
        out.append(row)
    return out

P2_HISTORY_PATH = os.path.join(ds.FORECAST_DIR, 'p2_forecast_history.json')

def load_p2_history():
    try:
        return json.load(open(P2_HISTORY_PATH))
    except FileNotFoundError:
        return None

def save_p2_history(reference_iso, points):
    json.dump({'reference': reference_iso, 'points': points}, open(P2_HISTORY_PATH, 'w'), indent=1)

def p2_points_for_history(points_p2_full):
    """points_p2_full (from fan_chart_data.json) already has 'date'/'median'/p05.../p95 fields -
    just renamed to the 'value' key build_chart()'s to_series_point expects (same shape
    build_new_points() produces for Harney/Monroe)."""
    out = []
    for pt in points_p2_full:
        row = {'date': pt['date'], 'value': pt['median']}
        if 'p05' in pt:
            row['p05'], row['p95'] = pt['p05'], pt['p95']
        out.append(row)
    return out

def build_p2_correction_chart(data):
    """Wooley model's own "previous forecast vs. actual vs. new forecast" chart - same concept as
    the Harney/Monroe charts above, but for Wooley model's own Jesup-level trajectory. There's no
    real NOAA-drawn PNG to overlay here (Wooley model is this project's own model, not NWS's), so
    this is always the hand-drawn build_chart() reconstruction. Keyed off Wooley model's own
    6-hourly reference bin (points_p2_full[0]['date']), not NWS's issuance - the two update on
    independent schedules, but this only actually runs when main() below is already rebuilding
    (i.e. an NWS issuance changed), so in practice it still only fires once per email cycle."""
    p2_full = data['points_p2_full']
    p2_reference = p2_full[0]['date']
    hist = load_p2_history()
    new_points = p2_points_for_history(p2_full)
    if hist is not None:
        now = datetime.datetime.now(datetime.timezone.utc)
        gap = now - parse_dt(hist['reference'])
        if gap > MAX_GAP:
            print(f'  previous Wooley model forecast history is stale ({gap.days}d old, likely a '
                  f'long dormancy) - reseeding baseline instead of comparing across it')
            hist = None
    if hist is None:
        print("No previous Wooley model forecast on record yet - saving this cycle as the baseline.")
        save_p2_history(p2_reference, new_points)
        return False
    if hist['reference'] == p2_reference:
        print("Wooley model's reference bin unchanged since last saved history - nothing new to compare.")
        return False
    actual = p.fetch_jesup_series(parse_dt(hist['reference']))
    wrote = build_chart('personal2', os.path.join(DASHBOARD_DIR, 'personal2_correction.png'), hist['reference'], hist['points'],
                         p2_reference, new_points, actual, new_line_color=bec.P2_LINE,
                         title_label='Wooley model')
    save_p2_history(p2_reference, new_points)
    return wrote

def main():
    data = json.load(open(os.path.join(DASHBOARD_DIR, 'fan_chart_data.json')))
    issued_h = data['nws_issued_harney']
    issued_m = data['nws_issued_monroe']
    nws_pts = [pt for pt in data['points'] if pt['source'] == 'nws']

    # Archive this cycle's real NWS HEFS chart now, regardless of whether anything else below
    # finds a "previous" to compare against yet - it's THIS cycle's own chart that a FUTURE run
    # will want once this cycle becomes the previous one.
    archive_current_png('GENF1', issued_h)
    archive_current_png('SNFF1', issued_m)

    hist = load_history()
    if hist is not None:
        oldest_issued = min(parse_dt(hist['harney']['issued']), parse_dt(hist['monroe']['issued']))
        now = datetime.datetime.now(datetime.timezone.utc)
        if now - oldest_issued > MAX_GAP:
            print(f'  previous forecast history is stale ({(now - oldest_issued).days}d old, likely a '
                  f'long dormancy) - reseeding baseline instead of a huge actual-data comparison')
            hist = None
    if hist is None:
        print('No previous forecast on record yet - saving this cycle as the baseline; '
              'correction charts will be available starting next cycle.')
        save_history(build_new_points('harney', nws_pts, issued_h),
                     build_new_points('monroe', nws_pts, issued_m), issued_h, issued_m)
        prune_archive('GENF1', {issued_h})
        prune_archive('SNFF1', {issued_m})
        build_p2_correction_chart(data)
        return
    if hist['harney']['issued'] == issued_h and hist['monroe']['issued'] == issued_m:
        print('Forecast issuance unchanged since last saved history - nothing new to compare.')
        prune_archive('GENF1', {issued_h})
        prune_archive('SNFF1', {issued_m})
        build_p2_correction_chart(data)
        return

    print('Building correction charts (previous forecast vs. actual vs. new forecast)...')
    harney_new_points = build_new_points('harney', nws_pts, issued_h)
    monroe_new_points = build_new_points('monroe', nws_pts, issued_m)

    # Prefer overlaying real data directly onto the REAL, archived NWS chart for the previous
    # cycle - only falls back to the hand-drawn reconstruction if that cycle's chart was never
    # successfully archived (e.g. the cycle right before this feature shipped) or the overlay
    # itself fails for some reason (a changed chart layout, an out-of-range calibration, etc.) -
    # never silently skips the chart entirely either way.
    wrote_h = False
    harney_png = archive_path('GENF1', hist['harney']['issued'])
    if os.path.exists(harney_png):
        # Start well BEFORE the stored issuance, not at it: the archived chart's own true
        # "observed" cutoff is its real generation time, which (as this project has repeatedly
        # found) can sit hours to days before the issuance timestamp used to calibrate it - fetching
        # from exactly that timestamp left a visible gap between where NOAA's own black line ends
        # and where the green overlay began, reading as a broken/discontinuous line. The extra
        # lookback costs nothing: render_png_overlay already drops any point that falls outside the
        # image's own pixel bounds, so points from before the chart's real start are silently
        # no-ops, not an error.
        harney_actual_navd88 = fetch_actual_series('02234000', p.HARNEY_NAVD88_OFFSET,
                                                    parse_dt(hist['harney']['issued']) - OVERLAY_LOOKBACK)
        try:
            wrote_h = render_png_overlay('harney', os.path.join(DASHBOARD_DIR, 'harney_correction.png'), hist['harney']['issued'],
                                          harney_png, harney_actual_navd88)
        except Exception as e:
            print(f'  harney PNG overlay failed ({e}) - falling back to the generated chart')
    if not wrote_h:
        harney_actual = fetch_actual_series('02234000', p.HARNEY_NAVD88_OFFSET, parse_dt(hist['harney']['issued']))
        harney_prev_points = ensure_band('harney', hist['harney']['points'], hist['harney']['issued'])
        wrote_h = build_chart('harney', os.path.join(DASHBOARD_DIR, 'harney_correction.png'), hist['harney']['issued'], harney_prev_points,
                               issued_h, harney_new_points, harney_actual)

    wrote_m = False
    monroe_png = archive_path('SNFF1', hist['monroe']['issued'])
    if os.path.exists(monroe_png):
        monroe_actual_navd88 = fetch_actual_series('02234500', p.MONROE_NAVD88_OFFSET,
                                                    parse_dt(hist['monroe']['issued']) - OVERLAY_LOOKBACK)
        try:
            wrote_m = render_png_overlay('monroe', os.path.join(DASHBOARD_DIR, 'monroe_correction.png'), hist['monroe']['issued'],
                                          monroe_png, monroe_actual_navd88)
        except Exception as e:
            print(f'  monroe PNG overlay failed ({e}) - falling back to the generated chart')
    if not wrote_m:
        monroe_actual = fetch_actual_series('02234500', p.MONROE_NAVD88_OFFSET, parse_dt(hist['monroe']['issued']))
        monroe_prev_points = ensure_band('monroe', hist['monroe']['points'], hist['monroe']['issued'])
        wrote_m = build_chart('monroe', os.path.join(DASHBOARD_DIR, 'monroe_correction.png'), hist['monroe']['issued'], monroe_prev_points,
                               issued_m, monroe_new_points, monroe_actual)

    save_history(harney_new_points, monroe_new_points, issued_h, issued_m)
    prune_archive('GENF1', {hist['harney']['issued'], issued_h})
    prune_archive('SNFF1', {hist['monroe']['issued'], issued_m})
    wrote_p2 = build_p2_correction_chart(data)
    print(f'  wrote {"harney_correction.png" if wrote_h else "(no harney chart)"}, '
          f'{"monroe_correction.png" if wrote_m else "(no monroe chart)"}, '
          f'{"personal2_correction.png" if wrote_p2 else "(no personal2 chart)"}; updated {HISTORY_PATH}')

if __name__ == '__main__':
    # Fails SOFTLY, unlike every other step in email_social_card.py's pipeline: these charts are
    # a nice-to-have addition to the email, not core forecast data, and email_social_card.py's own
    # pipeline treats any non-zero exit as fatal (skips the whole email rather than send stale/
    # partial data - correct for the forecast-data steps, too strict for this one). A real failure
    # here (e.g. USGS down for both retries) should cost the two correction charts, not the email.
    try:
        main()
    except Exception as e:
        print(f'  correction charts failed, continuing without them: {e}')
