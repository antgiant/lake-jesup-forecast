"""Two new chart families for the scheduled email, both requested directly by the user:

1. Plain lake-height charts, past 7 days, one per lake (Harney/Monroe/Jesup).
2. Rate-of-change charts (ft/day), one per lake plus one combined overlay - each smoothed by
   averaging consecutive RAW readings over a shared target duration (chart_markers.rate_of_change,
   RATE_SMOOTH_MINUTES), never by resampling into a coarser time bucket first. These charts are
   used to make real flooding decisions, so no averaging window is allowed to hide hours of
   already-available fresh data. No historical-storm reference lines on these charts, per explicit
   user direction - that comparison belongs on the Jeffrey Blair Abbott Predictor chart only
   (build_jeffrey_predictor.py), which still uses chart_markers.storm_rate_markers() for its own
   flood gate and candidate-analog eligibility.

All fetching/caching (including the Jesup offline-gauge fallback - see data_store.jesup_with_
fallback()) now lives in data_store.py, the project's centralized data store - this file just draws
charts from whatever it returns.

Usage: python build_trend_charts.py (no args; reads nothing, writes harney_height_7d.png /
monroe_height_7d.png / jesup_height_7d.png / harney_rate.png / monroe_rate.png / jesup_rate.png /
rate_combined.png; cache state now lives under cache/ via data_store.py)
"""
import datetime, math, os
import build_email_charts as bec
import chart_markers as cm
import data_store as ds

# This step's output lives in the sibling dashboard/ checkout, not this forecast/ repo - anchored
# to this script's own location.
DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dashboard')

# label, color (dataviz skill's validated categorical slots 1/2/3 - the only three that validate
# all-pairs in both light/dark, per references/palette.md - blue/orange already used for NWS/P2
# elsewhere in this project; aqua is the natural third slot for Jesup here)
LAKES = {
    'harney': ('Lake Harney', (42, 120, 214)),
    'monroe': ('Lake Monroe', (235, 104, 52)),
    'jesup': ('Lake Jesup', (27, 175, 122)),
}

# Thin accessors over data_store's cached series - kept under their original names here since the
# rest of this file (and build_jeffrey_predictor.py, which imports this module) already uses them.
def get_series(lake):
    return {'harney': ds.harney_series, 'monroe': ds.monroe_series, 'jesup': ds.jesup_series}[lake]()

ESTIMATED_COLOR = ds.ESTIMATED_COLOR
get_jesup_with_fallback = lambda series_by_lake=None: ds.jesup_with_fallback()

def to_height_points(series, now_utc, days_back=7):
    cutoff = now_utc - datetime.timedelta(days=days_back)
    out = []
    for t, v in series:
        t_utc = t.astimezone(datetime.timezone.utc)
        if t_utc < cutoff:
            continue
        out.append({'days_ahead': (t_utc - now_utc).total_seconds() / 86400.0, 'median': v})
    return out

def to_height_points_flagged(triples, now_utc, days_back=7):
    """Same as to_height_points, but for (datetime, value, is_estimated) triples - e.g.
    data_store.jesup_with_fallback()'s combined real+estimated series - keeping each point's own
    'estimated' flag so build_email_charts.draw_chart can color a SINGLE continuous line per-
    segment (see draw_chart's 'estimated_color' series key) instead of needing two separate series
    pre-split and re-stitched at the seam (data_store.split_estimated()'s old approach - broke as
    soon as a single gauge-offline window could produce more than one separate estimated run)."""
    cutoff = now_utc - datetime.timedelta(days=days_back)
    out = []
    for t, v, est in triples:
        t_utc = t.astimezone(datetime.timezone.utc)
        if t_utc < cutoff:
            continue
        out.append({'days_ahead': (t_utc - now_utc).total_seconds() / 86400.0, 'median': v, 'estimated': est})
    return out

# ---------------------------------------------------------------------------
# Rate-of-change chart - plain numeric ft/day y-axis (NOT feet+inches - rate is a different unit
# than height, so chart_markers.nice_y_ticks()/ft_in_tick() don't apply here), otherwise reusing
# build_email_charts' fonts/colors/margins/Eastern-midnight x-axis approach directly.
# ---------------------------------------------------------------------------
NICE_RATE_STEPS = [0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10]

def nice_rate_ticks(y_min, y_max, target_count=4):
    span = y_max - y_min
    raw_step = span / target_count if span > 0 else 1
    step = next((s for s in NICE_RATE_STEPS if s >= raw_step), math.ceil(raw_step))
    decimals = 0 if step >= 1 else (1 if step >= 0.1 else 2)
    first = math.ceil(y_min / step - 1e-9) * step
    ticks, v = [], first
    while v <= y_max + 1e-9:
        ticks.append(round(v, 6))
        v += step
    if not ticks:
        ticks = [round((y_min + y_max) / 2, 6)]
    return ticks, decimals

def draw_rate_chart(out_path, title, series, anchor_eastern, dark=False):
    """series: list of {'points': [{'days_ahead', 'rate'}], 'line_color', 'label'}. Plain rate of
    change only - no historical-storm reference lines here (those belong on the Jeffrey Blair
    Abbott Predictor chart specifically, per explicit user direction, not on the plain
    rate-of-change charts).

    dark: same convention as build_email_charts.draw_chart's own dark param - this chart has its
    own independent drawing loop (different axis/units), so it needs the identical color-remap
    treatment applied separately rather than inheriting it for free."""
    M, F = bec.M, bec.F
    SCALE, W, CHART_H = bec.SCALE, bec.W, bec.CHART_H
    INK, MUTED, BORDER, PAPER = bec.INK, bec.MUTED, bec.BORDER, bec.PAPER
    text_w = bec.text_w
    def c(color):
        return bec._DARK_REMAP.get(tuple(color), color) if dark else color

    all_pts = [pt for s in series for pt in s['points']]
    min_days = min([0] + [pt['days_ahead'] for pt in all_pts])
    max_days = max(pt['days_ahead'] for pt in all_pts)
    span = (max_days - min_days) or 1
    vals = [pt['rate'] for pt in all_pts] + [0.0]  # always include the zero reference line
    y_min, y_max = min(vals), max(vals)
    pad = (y_max - y_min) * 0.15 or 0.1
    y_min -= pad; y_max += pad

    y_ticks, decimals = nice_rate_ticks(y_min, y_max)
    y_tick_labels = [f'{v:.{decimals}f} ft/day' for v in y_ticks]
    from PIL import Image, ImageDraw
    scratch = Image.new('RGBA', (W, 10), (0, 0, 0, 0))
    probe = ImageDraw.Draw(scratch, 'RGBA')
    max_label_w = max(text_w(probe, lbl, F['axis']) for lbl in y_tick_labels)

    plot_l, plot_r = bec.EDGE_PAD_LEFT + max_label_w + 14 * SCALE, W - M['right']
    plot_t, plot_b = M['top'], M['top'] + CHART_H
    plot_w, plot_h = plot_r - plot_l, plot_b - plot_t

    def X(days): return plot_l + (days - min_days) / span * plot_w
    def Y(val): return plot_t + plot_h - (val - y_min) / (y_max - y_min) * plot_h

    legend_rows = 1 + (len(series) - 1) // 3  # rough; real wrap logic mirrors draw_chart below
    SCRATCH_H = M['top'] + CHART_H + bec.TICK_BLOCK_H + bec.LEGEND_TOP_GAP + bec.LEGEND_ROW_H * (legend_rows + 1) + bec.BOTTOM_PAD
    img = Image.new('RGBA', (W, SCRATCH_H), c(PAPER) + (255,))
    d = ImageDraw.Draw(img, 'RGBA')
    d.text((plot_l, 14 * SCALE), title, font=F['title'], fill=c(INK))

    for v, label in zip(y_ticks, y_tick_labels):
        yy = Y(v)
        is_zero = abs(v) < 1e-9
        d.line([(plot_l, yy), (plot_r, yy)], fill=c(INK if is_zero else BORDER), width=(2 * SCALE if is_zero else 2))
        tw = text_w(d, label, F['axis'])
        d.text((plot_l - 14 * SCALE - tw, yy - F['axis'].size // 2), label, font=F['axis'], fill=c(MUTED))

    for xx, wd, sub, tw, tw2 in bec.compute_x_ticks(d, X, min_days, max_days, anchor_eastern, show_backward_ticks=True):
        d.line([(xx, plot_t), (xx, plot_b)], fill=c(BORDER), width=2)
        d.text((xx - tw / 2, plot_b + 12 * SCALE), wd, font=F['axis'], fill=c(MUTED))
        d.text((xx - tw2 / 2, plot_b + 12 * SCALE + F['axis'].size + 4 * SCALE), sub, font=F['axis_sub'], fill=c(MUTED))

    for s in series:
        pts = s['points']
        if s.get('estimated_color'):
            # Same per-segment color-switching as build_email_charts._draw_flagged_line (this
            # chart has its own simpler drawing loop - different axis/units - so it isn't shared
            # code, but the logic is identical: one continuous line, no separate real/estimated
            # series to keep in sync, colored by whichever endpoint(s) are estimated).
            for pt0, pt1 in zip(pts, pts[1:]):
                xy = [(X(pt0['days_ahead']), Y(pt0['rate'])), (X(pt1['days_ahead']), Y(pt1['rate']))]
                if pt0.get('estimated') or pt1.get('estimated'):
                    bec._draw_dashed_line(d, xy, fill=c(s['estimated_color']), width=4 * SCALE)
                else:
                    d.line(xy, fill=c(s['line_color']), width=4 * SCALE, joint='curve')
        else:
            line = [(X(pt['days_ahead']), Y(pt['rate'])) for pt in pts]
            d.line(line, fill=c(s['line_color']), width=4 * SCALE, joint='curve')

    SW = 24 * SCALE
    legend_top = plot_b + bec.TICK_BLOCK_H + bec.LEGEND_TOP_GAP
    avail_w = plot_r - plot_l
    # A flagged (estimated_color-carrying) series plots as ONE line but still needs TWO legend
    # rows (real + estimated) - only add the estimated row if an estimated point actually appears
    # in this chart's own window, matching build_email_charts.draw_chart's same convention.
    legend_series = []
    for s in series:
        if s.get('estimated_color'):
            legend_series.append({'line_color': s['line_color'], 'label': s['label']})
            if s.get('estimated_label') and any(pt.get('estimated') for pt in s['points']):
                legend_series.append({'line_color': s['estimated_color'], 'label': s['estimated_label'], 'dashed': True})
        else:
            legend_series.append(s)
    series = legend_series
    rows, row, row_w = [], [], 0
    for s in series:
        item_w = SW + 6 * SCALE + text_w(d, s['label'], F['legend'])
        add_w = item_w + (bec.LEGEND_ITEM_GAP if row else 0)
        if row and row_w + add_w > avail_w:
            rows.append(row); row, row_w = [], 0; add_w = item_w
        row.append(s); row_w += add_w
    if row:
        rows.append(row)
    ly = legend_top
    for row in rows:
        lx = plot_l
        for s in row:
            d.line([(lx, ly + 8 * SCALE), (lx + SW, ly + 8 * SCALE)], fill=c(s['line_color']), width=4 * SCALE)
            d.text((lx + SW + 6 * SCALE, ly), s['label'], font=F['legend'], fill=c(MUTED))
            lx += SW + 6 * SCALE + text_w(d, s['label'], F['legend']) + bec.LEGEND_ITEM_GAP
        ly += bec.LEGEND_ROW_H
    content_bottom = ly + bec.BOTTOM_PAD

    final = img.crop((0, 0, W, int(content_bottom))).convert('RGB')
    final = final.resize((W // SCALE, int(content_bottom) // SCALE), Image.LANCZOS)
    final.save(out_path)
    print(f'wrote {out_path}')

RATE_SMOOTH_MINUTES_BY_LAKE = {
    # Harney/Monroe's native USGS 15-min readings step in coarse +/-0.01 ft increments (confirmed
    # directly against the live cache), which reads as a blocky, staircase-like line at a short
    # window even once the raw variance is already fairly small; Jesup's SJRWMD telemetry has no
    # comparable quantization artifact, so it needed a smaller bump to reach the same visual
    # jaggedness (not just the same variance - std alone understates this). All three landed on the
    # same duration after two rounds of explicit user feedback (Harney/Monroe needed much more
    # smoothing first, then Jesup itself needed more once the other two were fixed) - coincidence,
    # not an assumption that one shared constant would always be right; picked by directly
    # rendering and eyeballing each lake's chart against the others, not from variance alone. Still
    # zero added latency either way - every new native reading still immediately produces an
    # updated, freshly-timestamped output point; only the look-around kernel is wider. (chart_markers.
    # RATE_SMOOTH_MINUTES, used by is_flooding_now()'s flood gate on Jesup's own raw series, is a
    # separate, narrower constant - gate sensitivity and chart display smoothness are different
    # concerns.)
    'harney': 5760, 'monroe': 5760, 'jesup': 2880,
}

def to_rate_points(series, now_utc, lake, days_back=7):
    """series at native resolution -> chart_markers.rate_of_change() -> {'days_ahead', 'rate'}
    points restricted to the last `days_back` days (the rate computation itself still sees the
    full fetched series, so the smoothing window near "now" isn't starved of context). Smoothed
    over a target DURATION (RATE_SMOOTH_MINUTES_BY_LAKE), not a fixed point count - see
    rate_of_change's own docstring for why a fixed point count badly under-smooths Harney/Monroe's
    dense, quantization-noisy 15-min cadence."""
    rates = cm.rate_of_change(sorted(series), target_minutes=RATE_SMOOTH_MINUTES_BY_LAKE[lake])
    cutoff = now_utc - datetime.timedelta(days=days_back)
    out = []
    for t, r in rates:
        t_utc = t.astimezone(datetime.timezone.utc)
        if t_utc < cutoff:
            continue
        out.append({'days_ahead': (t_utc - now_utc).total_seconds() / 86400.0, 'rate': r})
    return out

def to_rate_points_flagged(triples, now_utc, lake, days_back=7):
    """Same as to_rate_points, but for (datetime, value, is_estimated) triples - e.g. Jesup's own
    combined real+estimated series - tagging each output rate point with an 'estimated' flag so
    draw_rate_chart can color it per-segment, same as the height chart. A rate point sits at the
    MIDPOINT between two adjacent raw readings, so there's no single raw point it belongs to -
    using whichever raw reading is nearest in time is a fine approximation for which color/dash
    style to draw that segment in."""
    series = sorted((t, v) for t, v, _ in triples)
    rates = cm.rate_of_change(series, target_minutes=RATE_SMOOTH_MINUTES_BY_LAKE[lake])
    cutoff = now_utc - datetime.timedelta(days=days_back)
    sorted_triples = sorted(triples)
    out = []
    for t, r in rates:
        t_utc = t.astimezone(datetime.timezone.utc)
        if t_utc < cutoff:
            continue
        nearest = min(sorted_triples,
                      key=lambda tv: abs((tv[0].astimezone(datetime.timezone.utc) - t_utc).total_seconds()))
        out.append({'days_ahead': (t_utc - now_utc).total_seconds() / 86400.0, 'rate': r,
                    'estimated': nearest[2]})
    return out

def main():
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    anchor_eastern = bec.to_eastern(now_utc)

    series_by_lake = {lake: get_series(lake) for lake in LAKES}

    # Jesup's own series gets the offline-gauge fallback applied once here, reused below for both
    # the height chart (needs the real/estimated split, for the two differently-colored segments)
    # and the rate chart (just needs the combined, deduplicated series - a rate computed straight
    # through an unmarked gap would otherwise show a misleadingly flat/zero stretch).
    jesup_triples = get_jesup_with_fallback(series_by_lake)
    jesup_combined = [(t, v) for t, v, _ in jesup_triples]
    est_count = sum(1 for _, _, est in jesup_triples if est)
    if est_count:
        print(f'  Jesup gauge appears offline - estimating {est_count} '
              f'point(s) via the Harney+Monroe formula')

    for lake, (label, color) in LAKES.items():
        if lake == 'jesup':
            height_series = [{'points': to_height_points_flagged(jesup_triples, now_utc), 'line_color': color,
                               'estimated_color': ESTIMATED_COLOR, 'band': False, 'label': f'{label} level',
                               'estimated_label': f'{label} level — ESTIMATED (gauge offline, Harney+Monroe formula)'}]
        else:
            height_series = [{'points': to_height_points(series_by_lake[lake], now_utc), 'line_color': color,
                               'band': False, 'label': f'{label} level'}]
        bec.draw_chart_both(os.path.join(DASHBOARD_DIR, f'{lake}_height_7d.png'), f'{label}: level, past 7 days', height_series,
                        anchor_eastern, show_backward_ticks=True)

    rate_pts_by_lake = {
        lake: (to_rate_points_flagged(jesup_triples, now_utc, lake) if lake == 'jesup'
               else to_rate_points(series_by_lake[lake], now_utc, lake))
        for lake in LAKES
    }

    def rate_series_dict(lake, label, color):
        s = {'points': rate_pts_by_lake[lake], 'line_color': color, 'label': label}
        if lake == 'jesup':
            s['estimated_color'] = ESTIMATED_COLOR
            s['estimated_label'] = f'{label} — ESTIMATED (gauge offline, Harney+Monroe formula)'
        return s

    def draw_rate_chart_both(out_path, title, series, anchor_eastern):
        draw_rate_chart(out_path, title, series, anchor_eastern)
        base, ext = os.path.splitext(out_path)
        draw_rate_chart(f'{base}_dark{ext}', title, series, anchor_eastern, dark=True)

    for lake, (label, color) in LAKES.items():
        draw_rate_chart_both(os.path.join(DASHBOARD_DIR, f'{lake}_rate.png'), f'{label}: rate of change, past 7 days (smoothed)',
                         [rate_series_dict(lake, f'{label} rate of change', color)], anchor_eastern)

    draw_rate_chart_both(os.path.join(DASHBOARD_DIR, 'rate_combined.png'), 'Rate of change, past 7 days (smoothed) — all three lakes',
                     [rate_series_dict(lake, label, color) for lake, (label, color) in LAKES.items()],
                     anchor_eastern)

if __name__ == '__main__':
    # Fails SOFTLY, same convention as build_correction_charts.py: these charts are a nice-to-have
    # addition, not core forecast data - a real failure here should cost these charts, not the
    # whole scheduled email.
    try:
        main()
    except Exception as e:
        print(f'  trend charts failed, continuing without them: {e}')
