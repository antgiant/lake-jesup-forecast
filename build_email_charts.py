"""Static PNG renderings of the dashboard's three charts (Compare/NWS/Wooley model), for the
emailed report - none of fan_chart_artifact.html's actual charts can appear in an email, since
they're built by client-side JavaScript and virtually no email client executes JS. Plain Pillow,
same Barlow/Barlow Condensed fonts and Eastern-midnight-aligned x-axis approach already used by
build_social_graphic_image.py, styled to match the dashboard's own CSS tokens (not the social
card's bulletin look) since this accompanies that card rather than replacing it.
"""
import datetime, json, math, os

# This step's input/output all live in the sibling dashboard/ checkout, not this forecast/ repo -
# anchored to this script's own location.
DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dashboard')
from PIL import Image, ImageDraw, ImageFont
import chart_markers as cm

SCALE = 2
W = 1100 * SCALE
CHART_H = 340 * SCALE  # the plotted area itself - fixed; only the legend space below grows/shrinks
M = {'top': 50 * SCALE, 'right': 70 * SCALE}  # 'right' was 30 - too narrow once a chart's own
                                               # domain ends exactly at days_ahead=0 ("now"), which
                                               # every existing (forward-looking, forecast) chart
                                               # never does but the past-only 7-day height/rate
                                               # charts always do: the always-added "now" x-tick
                                               # (tick_ddays always includes 0.0) then sits AT
                                               # plot_r, and half its weekday+date label overflowed
                                               # past the old margin into the canvas edge - caught
                                               # by actually rendering jesup_height_7d.png and
                                               # seeing a clipped date label at the right edge.
EDGE_PAD_LEFT = 20 * SCALE  # page edge to the widest y-axis label; the label's own width (measured
                            # per chart, since feet+inches labels vary in width with the precision
                            # nice_y_ticks() picks) makes up the rest of the left margin - see
                            # plot_l below. Replaces the old fixed M['left'] (70*SCALE), sized for
                            # short decimal-feet labels like "8.26" - too narrow for "8 FT 3.25 IN".
TICK_BLOCK_H = 12 * SCALE + 20 * SCALE + 4 * SCALE + 16 * SCALE  # gap + weekday line + gap + date-sub line
LEGEND_TOP_GAP = 22 * SCALE
LEGEND_ROW_H = 30 * SCALE
LEGEND_ITEM_GAP = 28 * SCALE
BOTTOM_PAD = 20 * SCALE

INK = (19, 29, 46)        # --ink-primary
MUTED = (135, 147, 166)   # --ink-muted
BORDER = (216, 224, 234)  # --border
PAPER = (255, 255, 255)
# Categorical slots 1 (blue) and 2 (orange) from the dataviz skill's validated default palette -
# this exact pair is part of its documented "first three slots validate all-pairs" subset (worst
# pair CVD deltaE 9.2 light / 9.4 dark, normal-vision 24.0 light / 20.9 dark - both clear of the
# CVD warn band), so NWS and Wooley model stay distinguishable for colorblind readers wherever
# they appear together (the Compare chart) as well as individually. Previously navy/purple, which
# was never validated and relies more on hue alone. Bands are no longer separate pre-mixed colors -
# draw_chart derives them from each series' own line_color at a fixed alpha (see BAND_OUTER_ALPHA/
# BAND_INNER_ALPHA there), so two overlapping bands blend instead of occluding one another.
NWS_LINE = (42, 120, 214)        # dataviz skill palette slot 1 (blue, #2a78d6)
P2_LINE = (235, 104, 52)         # dataviz skill palette slot 2 (orange, #eb6834)
OBSERVED = (19, 29, 46)
# Rain-arrow colors (Jeffrey Blair Abbott Predictor) - tied directly and ONLY to the sign of the
# rain-diff delta: wetter (positive, arrow up) is blue like rain; drier (negative, down) is orange.
# Module-level (not just local to draw_chart) so build_jeffrey_predictor.py's legend_extra entries
# can reference the exact same colors rather than duplicating the hex values.
ARROW_WETTER = (42, 120, 214)
ARROW_DRIER = (235, 104, 52)
ARROW_PX_PER_INCH = 12  # (* SCALE at point of use) - the rain arrows' own fixed length scale,
                         # independent of the chart's height (feet) axis. Previously the arrow's
                         # length WAS a height-equivalent (rain inches * ft_per_inch, ~0.14 ft/in)
                         # plotted through the same Y() as the lake curve - squeezed onto a multi-
                         # foot axis, a trivial rain difference and a decent one could draw nearly
                         # identical-looking arrows. The arrows compare a RAIN_ARROW_WINDOW_DAYS
                         # (14-day) trailing rain sum (build_jeffrey_predictor.py), not a single
                         # day, so differences routinely span several inches, occasionally more
                         # than that - picked (after an initial 40 badly overshot the chart, arrows
                         # clipping off the top/bottom) so an 8 in difference draws a clearly
                         # visible but still on-chart ~190px arrow.
ESTIMATED_COLOR = (168, 124, 24)  # muted amber - matches build_trend_charts.ESTIMATED_COLOR/
                                   # build_social_graphic_image.ESTIMATED (same hex, duplicated per
                                   # this project's small-independent-copy convention). Used for a
                                   # series' own anchor dot when its earliest point carries
                                   # `estimated: True` (Jesup's gauge was offline and this point
                                   # came from the Harney+Monroe translation formula instead of a
                                   # real SJRWMD reading) - never silently drawn in the normal
                                   # OBSERVED color, which would claim it as a real reading.
NOW_LINE_COLOR = (27, 175, 122)  # dataviz skill palette slot 3 (teal/green) - already used for
                                  # Jesup's own line in build_trend_charts.py's 7-day charts, but
                                  # not anywhere on THIS chart's or the social card's own palette
                                  # (navy/ink, amber, blue, orange, dark red, gray), so the "now"
                                  # marker reads as its own distinct thing rather than blending into
                                  # an existing series or reference line.

# Dark-mode counterparts, per explicit user request ("some charts are dark mode aware and some are
# not - can they all be"). The website's own SVG charts already adapt live (they're drawn with CSS
# custom properties, which the browser re-resolves whenever the page's theme changes), but these
# Pillow-rendered PNGs are baked once per cycle - a light-mode PNG embedded in a dark-themed page
# would read as a jarring white rectangle. draw_chart(dark=True) renders a SEPARATE PNG (the caller
# picks the output path/suffix) using this palette instead, matching the website's own
# :root[data-theme="dark"] CSS tokens exactly where one already exists, so a dark-mode PNG and the
# page's native dark-mode SVG charts share one consistent look.
DARK_INK = (233, 238, 247)       # --ink-primary (dark)
DARK_MUTED = (108, 120, 144)     # --ink-muted (dark)
DARK_BORDER = (34, 49, 80)       # --border (dark)
DARK_PAPER = (17, 27, 48)        # --surface-raised (dark) - a chart's own "page" background
DARK_NWS_LINE = (127, 176, 236)  # --accent-line (dark)
DARK_P2_LINE = (240, 151, 95)    # --accent-line-alt (dark)
DARK_NOW_LINE_COLOR = (74, 214, 163)    # same lightening treatment as the website's own tokens
                                         # above, applied to this one (no website CSS var exists
                                         # for it, since the SVG charts have no "now" line)
DARK_STORM_COLOR = DARK_INK             # same role chart_markers.STORM_COLOR plays in light mode
                                         # (matches that module's own "= the social card's INK")
DARK_PERSONAL_COLOR = (219, 110, 110)   # lightened from chart_markers.PERSONAL_COLOR's dark brick
                                         # red - same hue, raised lightness for contrast against a
                                         # dark background, distinct from the lighter red below
DARK_ESTIMATED_COLOR = (214, 166, 86)   # lightened amber
DARK_ACTUAL_COLOR = (237, 125, 125)     # lightened from (191, 42, 42) - the recurring "actual
                                         # observed" red build_correction_charts.py/build_jeffrey_
                                         # predictor.py/build_storm_overlay_charts.py all share

# Keyed by VALUE, not by which constant happens to hold it - several of the names above are the
# exact same RGB tuple on purpose (ARROW_WETTER==NWS_LINE, ARROW_DRIER==P2_LINE, OBSERVED==INK), so
# one entry here covers every alias at once. Colors chosen by a CALLER and baked into a series/
# arrow/storm_peaks/crest_marker dict before draw_chart ever sees them can only be theme-swapped by
# matching their VALUE this way - the caller resolved e.g. bec.NWS_LINE to a plain tuple long
# before any light/dark decision gets made here.
_DARK_REMAP = {
    PAPER: DARK_PAPER, INK: DARK_INK, MUTED: DARK_MUTED, BORDER: DARK_BORDER,
    NWS_LINE: DARK_NWS_LINE, P2_LINE: DARK_P2_LINE, NOW_LINE_COLOR: DARK_NOW_LINE_COLOR,
    cm.STORM_COLOR: DARK_STORM_COLOR, cm.PERSONAL_COLOR: DARK_PERSONAL_COLOR,
    ESTIMATED_COLOR: DARK_ESTIMATED_COLOR, (191, 42, 42): DARK_ACTUAL_COLOR,
}

F = {
    'title': ImageFont.truetype('fonts/BarlowCondensed-ExtraBold.ttf', 30 * SCALE),
    'axis': ImageFont.truetype('fonts/Barlow-SemiBold.ttf', 20 * SCALE),
    'axis_sub': ImageFont.truetype('fonts/Barlow-Regular.ttf', 16 * SCALE),
    'legend': ImageFont.truetype('fonts/Barlow-SemiBold.ttf', 17 * SCALE),
    'tag': ImageFont.truetype('fonts/BarlowCondensed-Bold.ttf', 18 * SCALE),
}

def ft_in(value_ft):
    """'8 FT 3 IN' - same whole feet+inches convention used throughout this project."""
    total_in = round(value_ft * 12)
    f, i = divmod(total_in, 12)
    return f'{f} FT {i} IN'

def to_eastern(dt_utc):
    year = dt_utc.year
    def nth_sunday(month, n):
        d = datetime.date(year, month, 1)
        first_sunday = d + datetime.timedelta(days=(6 - d.weekday()) % 7)
        return first_sunday + datetime.timedelta(weeks=n - 1)
    dst_start = nth_sunday(3, 2)
    dst_end = nth_sunday(11, 1)
    is_dst = dst_start <= dt_utc.date() < dst_end
    offset = datetime.timedelta(hours=-4 if is_dst else -5)
    return dt_utc + offset

def parse_dt(s):
    return datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))

def text_w(d, s, font):
    return d.textbbox((0, 0), s, font=font)[2]

BAND_OUTER_ALPHA = 31  # ~12% - reproduces the original single-series outer tint over a white page
BAND_INNER_ALPHA = 77  # ~30% - reproduces the original single-series inner tint over a white page

def _draw_dashed_line(d, points, fill, width):
    """Same visual role as d.line(points, ...) but alternating dash/gap segments - used for a
    series flagged dashed=True (e.g. the Jeffrey Blair Abbott Predictor's "projected" line), which
    plain ImageDraw has no built-in support for. Walks each segment's own length rather than
    assuming uniform point spacing, so it looks right regardless of how the caller's points were
    generated."""
    dash, gap = 14 * SCALE, 10 * SCALE
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len == 0:
            continue
        ux, uy = (x1 - x0) / seg_len, (y1 - y0) / seg_len
        pos, draw_on = 0.0, True
        while pos < seg_len:
            step = dash if draw_on else gap
            end = min(pos + step, seg_len)
            if draw_on:
                d.line([(x0 + ux * pos, y0 + uy * pos), (x0 + ux * end, y0 + uy * end)], fill=fill, width=width)
            pos, draw_on = end, not draw_on

def _draw_flagged_line(d, pts, X, Y, real_color, estimated_color, width):
    """Draws ONE continuous line from a series whose points each carry their own 'estimated' bool
    (e.g. data_store.jesup_with_fallback()'s combined real+estimated series) - no separate 'real'/
    'estimated' series to keep in sync. Replaces an earlier design (data_store.split_estimated())
    that split into two parallel lists and re-stitched them with a prepended anchor point; that
    broke the instant a single call could produce MULTIPLE separate estimated runs (one per outage
    window, not just one trailing tail) - the prepended anchor was always the single GLOBAL last
    real point, so a second/later estimated run drew a line backward in time to that one anchor, and
    the gap between two estimated runs (which is real, already-shown data) got a spurious connector
    drawn straight across it too. A single already-chronological series with a per-point flag has no
    seams to get wrong: consecutive points are always drawn as one segment, colored and dashed by
    whether EITHER endpoint is estimated (so the one shared transition point's connecting segment
    always reads as the estimate taking over, not as a trailing real segment)."""
    for p0, p1 in zip(pts, pts[1:]):
        xy = [(X(p0['days_ahead']), Y(p0['median'])), (X(p1['days_ahead']), Y(p1['median']))]
        if p0.get('estimated') or p1.get('estimated'):
            _draw_dashed_line(d, xy, fill=estimated_color, width=width)
        else:
            d.line(xy, fill=real_color, width=width, joint='curve')

def compute_x_ticks(d, X, min_days, max_days, anchor_eastern, show_backward_ticks=False,
                     font_axis=None, font_axis_sub=None, scale=None, text_w_fn=None):
    """Real Eastern-midnight x-axis ticks for [min_days, max_days], forward from "now" always (the
    convention every chart in this project already used), backward too when show_backward_ticks -
    opt-in, since every EXISTING chart here is forward-looking (a forecast) and never needed a
    backward walk; the past-covering 7-day height/rate charts (and the Jeffrey predictor's own
    variable-length "since onset" window) do, across their whole domain. Always includes the fixed
    "now" tick (days_ahead=0), same as before. Returns [(xx, wd, sub, tw, tw2), ...] in left-to-
    right order, ready to draw.

    Picks ONE uniform day-STEP for every kept tick (every day, every 2nd day, every 3rd, ...) sized
    to the WIDEST label among every candidate - not a greedy per-label collision check (each kept
    tick's OWN width against its neighbor), which produces visibly UNEVEN spacing whenever label
    width varies day to day (e.g. a single-digit day-of-month like "12/1" is narrower than a two-
    digit one like "11/17", so it could sit closer to its neighbor than other ticks can - caught
    live on a 23-day window: a run of 2-day gaps with one surprising 1-day gap in the middle, right
    where the narrower labels happened to fall). A single shared step guarantees even spacing
    regardless of which individual days happen to have narrower/wider labels that day.

    "now" gets special treatment ONLY when it's an EDGE of the plotted range (a forward-only
    forecast chart, where it's simply the leftmost point, or a past-only trend chart, where it's
    the rightmost): there, it's kept at its exact fractional position (dday=0.0, matching the
    anchor dot exactly), same as always.

    When "now" is INTERIOR instead (real past data behind it AND a future projection ahead - the
    Jeffrey predictor's case), it gets NO special treatment at all, per explicit user choice. An
    earlier version force-added a tick at the exact dday=0.0 moment on top of an otherwise-uniform
    midnight grid - but "now" (some time during today) doesn't share that grid's phase, so forcing
    it in still broke the rhythm right at that one boundary (caught live: a user still saw an odd
    short gap right next to "today," even after the rest of the grid became perfectly even).
    Simply dropping that forced tick doesn't fix it either: the regular grid's own phase (forward
    counting from TOMORROW's midnight, backward counting from TODAY's) are a half-step out of sync
    with each other, so the gap spanning "now" would still come out wrong (now too WIDE instead of
    too narrow). The actual fix: anchor the ENTIRE grid (both directions) on TODAY's own midnight
    instead of on the exact "now" moment - today then becomes a perfectly ordinary, non-special
    grid point (it'll still show today's correct date), uniformly spaced from its neighbors on
    both sides by construction, with no fractional-offset special case needed anywhere.

    font_axis/font_axis_sub/scale/text_w_fn default to this module's own F['axis']/F['axis_sub']/
    SCALE/text_w (every existing caller's actual behavior, unchanged) - added so a caller drawing
    with its OWN font objects/scale (build_social_graphic_image.py, which has never shared this
    module's F/SCALE) can still get this exact uniform-step algorithm instead of a second,
    independently-maintained copy that's free to drift back out of sync with it."""
    font_axis = font_axis or F['axis']
    font_axis_sub = font_axis_sub or F['axis_sub']
    scale = SCALE if scale is None else scale
    text_w_fn = text_w_fn or text_w
    now_is_interior = min_days < -1e-9 and max_days > 1e-9
    forward, backward = [], []
    if now_is_interior:
        today_midnight = datetime.datetime(anchor_eastern.year, anchor_eastern.month, anchor_eastern.day,
                                            tzinfo=anchor_eastern.tzinfo)
        i = 0
        while True:
            midnight = today_midnight + datetime.timedelta(days=i)
            dday = (midnight - anchor_eastern).total_seconds() / 86400.0
            if dday > max_days + 1e-9:
                break
            forward.append((i, dday))
            i += 1
        i = 1
        while True:
            midnight = today_midnight - datetime.timedelta(days=i)
            dday = (midnight - anchor_eastern).total_seconds() / 86400.0
            if dday < min_days - 1e-9:
                break
            backward.append((-i, dday))
            i += 1
    else:
        next_midnight = datetime.datetime(anchor_eastern.year, anchor_eastern.month, anchor_eastern.day,
                                           tzinfo=anchor_eastern.tzinfo) + datetime.timedelta(days=1)
        forward = [(0, 0.0)]
        i = 1
        while True:
            midnight = next_midnight + datetime.timedelta(days=i - 1)
            dday = (midnight - anchor_eastern).total_seconds() / 86400.0
            if dday > max_days + 1e-9:
                break
            forward.append((i, dday))
            i += 1
        if show_backward_ticks:
            i = 1
            while True:
                midnight = next_midnight - datetime.timedelta(days=i)
                dday = (midnight - anchor_eastern).total_seconds() / 86400.0
                if dday < min_days - 1e-9:
                    break
                backward.append((-i, dday))
                i += 1

    def label_for(dday):
        dt = anchor_eastern + datetime.timedelta(days=dday)
        wd, sub = dt.strftime('%a'), f'{dt.month}/{dt.day}'
        return wd, sub, text_w_fn(d, wd, font_axis), text_w_fn(d, sub, font_axis_sub)

    all_candidates = forward + backward
    if len(all_candidates) == 1:
        wd, sub, tw, tw2 = label_for(0.0)
        return [(X(0.0), wd, sub, tw, tw2)]
    max_half_w = max(max(c[2], c[3]) for c in (label_for(dday) for _, dday in all_candidates)) / 2
    pixels_per_day = X(1.0) - X(0.0)
    min_day_step = (max_half_w * 2 + 8 * scale) / pixels_per_day if pixels_per_day else 1
    step = max(1, math.ceil(min_day_step - 1e-9))

    kept = sorted(((i, dday) for i, dday in all_candidates if i % step == 0), key=lambda t: t[1])

    # A final collision pass, left to right - a safety net now, not the primary selection: the only
    # boundary that can still be tighter than `step` days is the one immediately adjacent to "now"
    # (see this function's own docstring for why), everywhere else the grid is already uniform.
    out, prev_right_edge, prev_label = [], None, None
    for _, dday in kept:
        wd, sub, tw, tw2 = label_for(dday)
        xx = X(dday)
        half_w = max(tw, tw2) / 2
        if (wd, sub) == prev_label:
            continue
        if prev_right_edge is not None and xx - half_w < prev_right_edge + 8 * scale:
            continue
        out.append((xx, wd, sub, tw, tw2))
        prev_right_edge = xx + half_w
        prev_label = (wd, sub)
    return out

def draw_chart(out_path, title, series, anchor_eastern, storm_peaks=None, extra_items=None, arrows=None,
               show_backward_ticks=False, relative_ticks=False, crest_marker=None, legend_extra=None,
               show_now_line=False, dark=False):
    """series: list of dicts {points, line_color, band (bool), label, dashed (bool, default
    False), anchor_dot (bool, default True)}. `dashed` draws that series as a dash pattern instead
    of a solid line (_draw_dashed_line) - added for the Jeffrey Blair Abbott Predictor's "projected"
    series, which needs to visually read as less certain than the "observed"/"historical" solid
    lines it shares an axis with. `anchor_dot` controls whether that series' own earliest point
    gets the usual observed-anchor ellipse - default True preserves every existing caller's
    behavior; set False on a series that picks up exactly where another one left off (e.g. the
    predictor's "projected" series starts exactly where "observed" ends - a second dot stacked on
    the first one would just be clutter, not new information).

    legend_extra: optional list of {'line_color', 'label', 'dashed' (optional)} dicts, rendered as
    additional legend entries (swatch + text, same as a real series) with no corresponding plotted
    line - added so the Jeffrey Blair Abbott Predictor's rain arrows (wetter/drier, up/down) and
    crest marker can explain themselves in the legend instead of appearing unlabeled.

    crest_marker: optional {'days_ahead', 'value', 'label'} dict - draws a single distinct point
    marker plus a tag (same visual language as a storm-peak tag) at that one (x, y) location,
    unconditional of whether it falls in the past or future portion of the chart - added for the
    Jeffrey Blair Abbott Predictor's single combined "Crest" marker (height + date/time), which the
    user wants shown whether the crest turns out to be already-observed or still projected.

    show_now_line: draws a dashed vertical reference line at days_ahead=0 in NOW_LINE_COLOR (a
    color used nowhere else on this chart or the social card), with its own "Now" legend entry -
    added per explicit user request for a visually distinct marker of the current moment, most
    useful on a chart like the Jeffrey predictor's where "now" sits INTERIOR to the plotted range
    (real history on one side, a projection on the other) rather than at an edge.

    relative_ticks: y-axis in plain signed "+1 FT"/"-1 FT" labels relative to 0 (chart_markers.
    nice_signed_ticks/signed_ft_label) instead of absolute feet+inches (nice_y_ticks/ft_in_tick) -
    for the Jeffrey Blair Abbott Predictor chart, whose historical-analog series is height-shifted
    by construction, so an absolute label would misleadingly suggest that's the real elevation that
    historical event actually reached. Caller is responsible for already having re-based every
    series' own values around that same zero point (typically "today's real current level").

    arrows: optional list of {'days_ahead', 'base_value', 'delta_in', 'label' (optional)} dicts,
    each drawn as a short vertical arrow anchored at (days_ahead, base_value) via this function's
    own X()/Y() closures - added for the predictor's rainfall-difference arrows. The arrow's LENGTH
    is `delta_in` on its own fixed ARROW_PX_PER_INCH scale, NOT a height-equivalent run through
    Y() - a rain difference is a far smaller number of feet than this chart's own height axis
    spans, so plotting it on that same axis made a trivial and a decent rain difference draw
    nearly identical-looking arrows (see ARROW_PX_PER_INCH's own docstring). Direction/color = more
    (up, blue) or less (down, orange) rain than the matched historical analog that day. Drawn after
    the main lines, before the storm-peak reference lines.

    storm_peaks/extra_items: when provided (the Jesup-level NWS/Wooley model/Compare charts, NOT
    the Harney/Monroe correction charts, which plot a different axis these don't belong on), draws
    the same historical-storm-peak and (personal variant only) property-threshold reference lines
    as the social card, using the identical shared logic in chart_markers.py - including expanding
    the y-domain to pull in the nearest peak, so "which floods show up" can never drift between
    the social card and these charts.

    Bands are drawn as the
    series' own line_color at a fixed low alpha (not a separate pre-mixed color) specifically so
    two overlapping bands (the Compare chart; previous-vs-new in the correction charts) actually
    blend together where they overlap, instead of whichever series draws second fully hiding the
    first - real alpha compositing via PIL's 'RGBA' draw mode, not a pre-computed pastel that was
    only ever correct for a single band alone on a white page.

    Canvas height is content-driven (same pattern build_social_graphic_image.py uses): the legend
    can need anywhere from one row (short labels, e.g. "NWS median") to several (the correction
    charts' long "Previous forecast (issued ...)" labels don't all fit on one line at this width) -
    a fixed-height canvas either overlapped the x-axis labels or truncated the legend rather than
    wrapping. Draws onto a generously-tall scratch canvas, then crops to whatever the legend
    actually needed - never shrinks the legend font to force a fit, since unreadably-small legend
    text is worse than a taller image.

    dark: renders this same chart in its dark-mode palette instead (see _DARK_REMAP) - the caller
    picks a different out_path (e.g. a '_dark' suffix) and is responsible for calling this twice if
    both variants are wanted. Every color used below - this function's own axis/grid/legend ink as
    well as whatever a series/arrows/storm_peaks/crest_marker dict supplies - passes through the
    local c() helper, which is a no-op when dark=False.
    """
    def c(color):
        return _DARK_REMAP.get(tuple(color), color) if dark else color

    SCRATCH_H = (M['top'] + CHART_H + TICK_BLOCK_H + LEGEND_TOP_GAP
                 + LEGEND_ROW_H * (len(series) + len(legend_extra or [])) + BOTTOM_PAD)
    img = Image.new('RGBA', (W, SCRATCH_H), c(PAPER) + (255,))
    d = ImageDraw.Draw(img, 'RGBA')

    all_pts = [p for s in series for p in s['points']]
    min_days = min([0] + [p['days_ahead'] for p in all_pts])
    max_days = max(p['days_ahead'] for p in all_pts)
    span = (max_days - min_days) or 1
    vals = [p['median'] for p in all_pts] + \
           [p[k] for s in series for p in s['points'] for k in ('p05', 'p95') if k in p]
    y_min, y_max = min(vals), max(vals)
    pad = (y_max - y_min) * 0.12 or 0.5
    y_min -= pad; y_max += pad
    if storm_peaks:
        y_min, y_max = cm.expand_domain_for_peaks(y_min, y_max, storm_peaks)

    # y-axis ticks: feet+inches snapped to a "nice" inch step (cm.nice_y_ticks), not 5 equal
    # real-valued divisions labeled with independently-rounded decimal feet, per explicit request.
    # Shared with the social card and the correction charts (cm.ft_in_tick) so the axis convention
    # can never drift between them. Computed before plot_l since the left margin has to fit
    # whichever labels nice_y_ticks() actually picked - feet+inches labels vary in width with the
    # precision chosen (e.g. "8 FT 3 IN" vs "8 FT 3.25 IN" for a narrower-span chart).
    if relative_ticks:
        y_ticks = cm.nice_signed_ticks(y_min, y_max)
        y_tick_labels = [cm.signed_ft_label(v) for v in y_ticks]
    else:
        y_ticks, y_decimals = cm.nice_y_ticks(y_min, y_max)
        y_tick_labels = [cm.ft_in_tick(v, y_decimals) for v in y_ticks]
    max_label_w = max(text_w(d, lbl, F['axis']) for lbl in y_tick_labels)

    plot_l, plot_r = EDGE_PAD_LEFT + max_label_w + 14 * SCALE, W - M['right']
    plot_t, plot_b = M['top'], M['top'] + CHART_H
    plot_w, plot_h = plot_r - plot_l, plot_b - plot_t

    def X(days): return plot_l + (days - min_days) / span * plot_w
    def Y(val): return plot_t + plot_h - (val - y_min) / (y_max - y_min) * plot_h

    d.text((plot_l, 14 * SCALE), title, font=F['title'], fill=c(INK))

    for v, label in zip(y_ticks, y_tick_labels):
        yy = Y(v)
        d.line([(plot_l, yy), (plot_r, yy)], fill=c(BORDER), width=2)
        tw = text_w(d, label, F['axis'])
        d.text((plot_l - 14 * SCALE - tw, yy - F['axis'].size // 2), label, font=F['axis'], fill=c(MUTED))

    # x ticks: real Eastern midnights, skipping any that would overlap (or duplicate) the previous
    # label - see compute_x_ticks above.
    for xx, wd, sub, tw, tw2 in compute_x_ticks(d, X, min_days, max_days, anchor_eastern, show_backward_ticks):
        d.line([(xx, plot_t), (xx, plot_b)], fill=c(BORDER), width=2)
        d.text((xx - tw / 2, plot_b + 12 * SCALE), wd, font=F['axis'], fill=c(MUTED))
        d.text((xx - tw2 / 2, plot_b + 12 * SCALE + F['axis'].size + 4 * SCALE), sub, font=F['axis_sub'], fill=c(MUTED))

    # "Now" reference line - drawn with the other grid lines (before the bands/series data), so the
    # actual lines/arrows/crest marker still draw on top of it and stay fully legible.
    if show_now_line:
        now_x = X(0.0)
        _draw_dashed_line(d, [(now_x, plot_t), (now_x, plot_b)], fill=c(NOW_LINE_COLOR), width=3 * SCALE)

    # Bands first, in their own pass, each on a separate fully-transparent layer composited onto
    # the real image with Image.alpha_composite - plain ImageDraw does NOT blend a semi-transparent
    # fill against whatever's already in the image (confirmed directly: it just stores the fill's
    # own RGBA, overwriting rather than blending), so drawing two overlapping bands straight onto
    # one image would make the second one simply replace the first, not blend with it. Compositing
    # each series' band as its own layer is what actually lets two overlapping bands show both
    # colors, which is the entire point of using alpha here instead of a pre-mixed pastel.
    for s in series:
        band_pts = [p for p in s['points'] if 'p05' in p]
        if not (s.get('band') and band_pts):
            continue
        layer = Image.new('RGBA', img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer, 'RGBA')
        outer = [(X(p['days_ahead']), Y(p['p95'])) for p in band_pts] + \
                [(X(p['days_ahead']), Y(p['p05'])) for p in reversed(band_pts)]
        ld.polygon(outer, fill=c(s['line_color']) + (BAND_OUTER_ALPHA,))
        inner_pts = [p for p in band_pts if 'p25' in p]
        if inner_pts:
            inner = [(X(p['days_ahead']), Y(p['p75'])) for p in inner_pts] + \
                    [(X(p['days_ahead']), Y(p['p25'])) for p in reversed(inner_pts)]
            ld.polygon(inner, fill=c(s['line_color']) + (BAND_INNER_ALPHA,))
        img.alpha_composite(layer)
    d = ImageDraw.Draw(img, 'RGBA')  # re-bind: alpha_composite() above replaced img's pixel buffer

    for s in series:
        pts = s['points']
        if s.get('estimated_color'):
            _draw_flagged_line(d, pts, X, Y, c(s['line_color']), c(s['estimated_color']), 4 * SCALE)
        else:
            line = [(X(p['days_ahead']), Y(p['median'])) for p in pts]
            if s.get('dashed'):
                _draw_dashed_line(d, line, fill=c(s['line_color']), width=4 * SCALE)
            else:
                d.line(line, fill=c(s['line_color']), width=4 * SCALE, joint='curve')
        # mark each series' own earliest point (its "now"/reference anchor) - a series' own
        # anchor can sit slightly before days_ahead=0 (e.g. Wooley model's own reference bin lags
        # live "now" slightly), so this is per-series, not one single shared "observed" dot.
        # Opt out with anchor_dot=False for a series that picks up exactly where another one
        # left off (see draw_chart's own docstring) - a second dot stacked on the first would
        # just be clutter.
        if s.get('anchor_dot', True):
            first_pt = min(pts, key=lambda p: p['days_ahead'])
            ox, oy = X(first_pt['days_ahead']), Y(first_pt['median'])
            dot_color = c(ESTIMATED_COLOR) if first_pt.get('estimated') else c(OBSERVED)
            d.ellipse([ox - 7 * SCALE, oy - 7 * SCALE, ox + 7 * SCALE, oy + 7 * SCALE],
                       fill=dot_color, outline=c(PAPER), width=3)

    # Rainfall-difference arrows (Jeffrey Blair Abbott Predictor only) - x-position via this
    # function's own X() closure (same coordinate space as the lines above), but LENGTH via the
    # separate ARROW_PX_PER_INCH scale, NOT Y() - see that constant's own docstring for why (a
    # trivial and a decent rain difference used to draw nearly-identical-looking arrows once
    # squeezed onto the chart's own multi-foot height axis). Only the arrow's BASE (`base_value`)
    # uses Y(), to anchor it at the right point on the curve.
    # Tied directly and ONLY to the sign of a['delta_in'] (the caller's own rain-diff, in inches,
    # never pixel space) - wetter (positive, arrow points up) is blue like rain; drier (negative,
    # points down) is orange. No other meaning (not "toward/away from anything") - a prior
    # version's naming (ARROW_AWAY/ARROW_TOWARD) implied a relative-position concept that didn't
    # actually hold once the arrows were re-anchored to "now" instead of the historical line, which
    # is what caused both the direction bug and the color confusion this replaces (see
    # build_jeffrey_predictor.py's single_day_delta comment for the root cause).
    # (ARROW_WETTER/ARROW_DRIER/ARROW_PX_PER_INCH are module-level constants, not local here.)
    occupied_rects = []  # (x0, y0, x1, y1) of every tag drawn so far - crest_marker below auto-
                          # positions around these instead of risking an overlap.
    # Two passes: geometry/placement first (no drawing), THEN draw - the placement pass needs every
    # arrow's natural tag position before it can detect and resolve overlaps between NEIGHBORS, so
    # it can't be done arrow-by-arrow in a single pass the way drawing can.
    specs = []
    for a in (arrows or []):
        x = X(a['days_ahead'])
        y_from = Y(a['base_value'])
        arrow_px = a['delta_in'] * ARROW_PX_PER_INCH * SCALE
        if abs(arrow_px) < 2 * SCALE:  # no meaningful difference to show at this scale
            continue
        # Fly-out label dimensions computed FIRST (not just at draw time) so the arrow itself can
        # be clamped to leave room for it - a RAIN_ARROW_WINDOW_DAYS trailing-sum difference
        # (build_jeffrey_predictor.py) can be large enough, on its own independent ARROW_PX_PER_INCH
        # scale, that an unclamped arrow+label would run off the top/bottom of the plot entirely
        # (caught live: several arrows and their labels clipped clean off the chart).
        label = a.get('label')
        head, gap = 7 * SCALE, 4 * SCALE
        tag_w = tag_h = 0
        if label:
            pad_x, pad_y = 5 * SCALE, 3 * SCALE
            tw = text_w(d, label, F['axis_sub'])
            tag_w, tag_h = tw + pad_x * 2, F['axis_sub'].size + pad_y * 2
        reserved = head + gap + tag_h + 4 * SCALE  # breathing room past the label too
        if arrow_px > 0:  # points up (smaller pixel y)
            y_to = max(y_from - arrow_px, plot_t + reserved)
        else:
            y_to = min(y_from - arrow_px, plot_b - reserved)
        color = c(ARROW_WETTER) if a['delta_in'] > 0 else c(ARROW_DRIER)
        direction = 1 if y_to > y_from else -1
        tag_x = tag_y = None
        if label:
            tag_x = min(max(x - tag_w / 2, plot_l), plot_r - tag_w)
            tag_y = y_to + direction * head + (gap if direction > 0 else -gap - tag_h)
        specs.append({'x': x, 'y_from': y_from, 'y_to': y_to, 'color': color, 'direction': direction,
                      'head': head, 'label': label, 'tag_x': tag_x, 'tag_y': tag_y,
                      'tag_w': tag_w, 'tag_h': tag_h, 'staggered': False})

    # Declutter pass: on a chart with several arrows close together (adjacent days, or a big
    # difference next to a small one), their labels at each arrow's own natural (fixed-gap)
    # position can overlap - per explicit user request, fixed WITHOUT touching font size or arrow
    # length (arrow_px/y_to/y_from above are never altered past this point): colliding labels are
    # pushed further out along their OWN arrow's direction in a staircase until clear, with a thin
    # leader line back to the arrowhead so a label that's been pushed out is still unambiguously
    # tied to its own arrow rather than reading as the neighbor's.
    STAGGER_STEP = 3 * SCALE    # extra travel per collision level, beyond the label's own height -
                                # most of the separation comes from tag_h itself, this is just margin
    MAX_STAGGER_LEVELS = 6      # past this many vertical steps, stop climbing (likely pinned near
                                # the plot's own top/bottom edge with no more room that direction)
                                # and resolve whatever's left by sliding sideways instead
    def _rects_overlap(r1, r2):
        return not (r1[2] <= r2[0] or r2[2] <= r1[0] or r1[3] <= r2[1] or r2[3] <= r1[1])
    for dirn in (1, -1):
        group = sorted((s for s in specs if s['label'] and s['direction'] == dirn), key=lambda s: s['x'])
        placed = []
        for s in group:
            base_x, base_y = s['tag_x'], s['tag_y']
            x, y = base_x, base_y
            level = 0
            rect = (x, y, x + s['tag_w'], y + s['tag_h'])
            while any(_rects_overlap(rect, p) for p in placed) and level < MAX_STAGGER_LEVELS:
                level += 1
                y = max(plot_t, min(base_y + dirn * level * (s['tag_h'] + STAGGER_STEP), plot_b - s['tag_h']))
                rect = (x, y, x + s['tag_w'], y + s['tag_h'])
            # Vertical room can run out near a plot edge (e.g. a cluster of arrows right under the
            # peak, with little headroom above the curve before the chart's own top margin) before
            # every collision clears - slide right as a second-dimension fallback; there's reliably
            # more horizontal room mid-chart than vertical room pinned against an edge.
            shove = 0
            while any(_rects_overlap(rect, p) for p in placed):
                shove += s['tag_w'] + STAGGER_STEP
                new_x = min(base_x + shove, plot_r - s['tag_w'])
                if new_x == x:
                    break  # out of horizontal room too - accept the remaining overlap
                x = new_x
                rect = (x, y, x + s['tag_w'], y + s['tag_h'])
            if (x, y) != (base_x, base_y):
                s['tag_x'], s['tag_y'] = x, y
                s['staggered'] = True
            placed.append(rect)

    for s in specs:
        x, y_from, y_to, color, direction, head = s['x'], s['y_from'], s['y_to'], s['color'], s['direction'], s['head']
        d.line([(x, y_from), (x, y_to)], fill=color, width=3 * SCALE)
        d.polygon([(x, y_to), (x - head / 2, y_to - direction * head), (x + head / 2, y_to - direction * head)],
                  fill=color)
        # Fly-out label (the +/- inches of rain that arrow represents) - a small pill continuing
        # past the arrowhead in the same direction the arrow already points, so it never overlaps
        # the shaft or the triangle itself (and, once staggered, a thin leader line in its place).
        if s['label']:
            pad_x, pad_y = 5 * SCALE, 3 * SCALE
            tag_x, tag_y, tag_w, tag_h = s['tag_x'], s['tag_y'], s['tag_w'], s['tag_h']
            if s['staggered']:
                leader_from_y = y_to + direction * head
                leader_to_y = tag_y if direction > 0 else tag_y + tag_h
                leader_to_x = min(max(x, tag_x), tag_x + tag_w)  # nearest point ON the tag to the
                                                                  # arrow's own x - a straight drop
                                                                  # if the tag never moved sideways,
                                                                  # a diagonal to its near edge if it did
                d.line([(x, leader_from_y), (leader_to_x, leader_to_y)], fill=color, width=1 * SCALE)
            d.rounded_rectangle([tag_x, tag_y, tag_x + tag_w, tag_y + tag_h], radius=3 * SCALE, fill=color)
            d.text((tag_x + pad_x, tag_y + pad_y), s['label'], font=F['axis_sub'], fill=c(PAPER))
            occupied_rects.append((tag_x, tag_y, tag_x + tag_w, tag_y + tag_h))

    if crest_marker:
        cx, cy = X(crest_marker['days_ahead']), Y(crest_marker['value'])
        r = 7 * SCALE
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c(cm.STORM_COLOR), outline=c(PAPER), width=3)
        # Multi-line tag (one line per '\n'-separated piece of the label) - a single wide line was
        # found to obscure too much of the rest of the chart underneath it; stacking narrows the
        # box considerably at the cost of some extra height, which this chart has more room for.
        lines = crest_marker['label'].split('\n')
        pad_x, pad_y, line_h = 10 * SCALE, 8 * SCALE, F['tag'].size + 4 * SCALE
        tw = max(text_w(d, ln, F['tag']) for ln in lines)
        tag_w, tag_h = tw + pad_x * 2, line_h * len(lines) + pad_y * 2
        tag_gap = 10 * SCALE

        def _overlaps(r1, r2):
            return not (r1[2] <= r2[0] or r2[2] <= r1[0] or r1[3] <= r2[1] or r2[3] <= r1[1])

        # Try several candidate placements (above/below the marker, centered/shifted left/right)
        # and use the first that both stays within the plot area and doesn't collide with any
        # arrow fly-out tag already drawn - falls back to the simple "above, or below if no room"
        # placement (ignoring collisions) only if literally every candidate collides.
        # Vertical options tried FIRST, for every horizontal position, before moving horizontally
        # at all - per explicit user preference (vertical movement reads as "still pointing at the
        # same thing," a horizontal shift more easily reads as "pointing at something else nearby").
        # FOUR vertical tiers (not just one above/below pair) - added after the marker ended up far
        # to the LEFT despite that preference: the crest sits near the chart's own RIGHT edge often
        # enough (a near-term crest), where every rightward horizontal candidate clamps to the same
        # pinned position as dx_frac=0 (no room left to actually shift right), collapsing 3 of the
        # 5 horizontal options into duplicates of each other - leaving only the two LEFTWARD shifts
        # as genuinely different fallbacks once both close vertical slots collide with an arrow tag,
        # which is why it jumped all the way to the most extreme one instead of a small nearby
        # nudge. A second, farther-spaced tier in each vertical direction gives real alternatives
        # that don't require moving horizontally at all before resorting to that.
        dy_options = (
            -(r + tag_gap + tag_h),                  # just above
            r + tag_gap,                              # just below
            r + tag_gap * 2 + tag_h,                  # further below - clears one row of tags
            -(r + tag_gap * 2 + tag_h * 2),            # further above - clears one row of tags
        )
        candidates = []
        for dx_frac in (0.0, -0.9, 0.9, -1.8, 1.8):                  # centered, then shifted
            for dy in dy_options:
                tx = min(max(cx + dx_frac * tag_w - tag_w / 2, plot_l), plot_r - tag_w)
                ty = cy + dy
                candidates.append((tx, ty))
        tag_x = tag_y = None
        for tx, ty in candidates:
            rect = (tx, ty, tx + tag_w, ty + tag_h)
            if ty < plot_t:
                continue
            if any(_overlaps(rect, occ) for occ in occupied_rects):
                continue
            tag_x, tag_y = tx, ty
            break
        if tag_x is None:  # every candidate collided - fall back to the original simple placement
            tag_x = min(max(cx - tag_w / 2, plot_l), plot_r - tag_w)
            tag_y = cy - r - tag_gap - tag_h
            if tag_y < plot_t:
                tag_y = cy + r + tag_gap

        # Thin leader line from the dot to whichever edge of the box faces it - the anti-overlap
        # search above can shift the box sideways (or further away) to dodge a collision, which
        # otherwise leaves it with nothing visually tying it back to its own point (caught live:
        # the box landed well to the side of the dot with no indication the two were related).
        # Drawn BEFORE the box itself so the box's own fill cleanly covers the line's far end;
        # the near end just touches the dot's own edge, which needs no separate cleanup.
        box_edge_y = tag_y if tag_y > cy else tag_y + tag_h
        anchor_x = min(max(cx, tag_x), tag_x + tag_w)
        d.line([(cx, cy), (anchor_x, box_edge_y)], fill=c(cm.STORM_COLOR), width=2 * SCALE)

        d.rounded_rectangle([tag_x, tag_y, tag_x + tag_w, tag_y + tag_h], radius=4 * SCALE, fill=c(cm.STORM_COLOR))
        for i, ln in enumerate(lines):
            lw = text_w(d, ln, F['tag'])
            d.text((tag_x + tag_w / 2 - lw / 2, tag_y + pad_y + i * line_h), ln, font=F['tag'], fill=c(PAPER))

    # Reference lines (historical storm peaks always; property thresholds only on the personal
    # variant) - same stacking logic as the social card's, scoped to THIS chart's own plot bounds.
    if storm_peaks:
        TAG_GAP = 4 * SCALE
        next_top = plot_t
        for value, label_text, color in reversed(cm.in_range_markers(y_min, y_max, storm_peaks, extra_items)):
            color = c(color)
            yy = Y(value)
            for seg_x in range(int(plot_l), int(plot_r), 16 * SCALE):
                d.line([(seg_x, yy), (min(seg_x + 9 * SCALE, plot_r), yy)], fill=color, width=2 * SCALE)
            label = f"{label_text} · {ft_in(value)}"
            tw = text_w(d, label, F['tag'])
            tag_w, tag_h = tw + 20 * SCALE, 32 * SCALE
            tag_x = plot_r - tag_w
            tag_y = max(yy - tag_h, next_top)
            tag_y = min(tag_y, plot_b - tag_h)
            next_top = tag_y + tag_h + TAG_GAP
            d.rounded_rectangle([tag_x, tag_y, tag_x + tag_w, tag_y + tag_h], radius=4 * SCALE, fill=color)
            d.text((tag_x + tag_w / 2 - tw / 2, tag_y + (tag_h - F['tag'].size) / 2 - 3 * SCALE),
                   label, font=F['tag'], fill=c(PAPER))

    # legend - wraps onto as many rows as needed (never shrinks text to force a fit onto one row)
    SW = 24 * SCALE  # swatch width
    legend_top = plot_b + TICK_BLOCK_H + LEGEND_TOP_GAP
    avail_w = plot_r - plot_l
    # A flagged (estimated_color-carrying) series plots as ONE line but still needs TWO legend rows
    # (real + estimated) - only add the estimated row if an estimated point actually appears in this
    # chart's own window, same as the old two-series design only ever added its second series then.
    legend_items = []
    for s in series:
        if s.get('estimated_color'):
            legend_items.append({'line_color': s['line_color'], 'label': s['label']})
            if s.get('estimated_label') and any(p.get('estimated') for p in s['points']):
                legend_items.append({'line_color': s['estimated_color'], 'label': s['estimated_label'], 'dashed': True})
        else:
            legend_items.append(s)
    legend_items += (legend_extra or [])
    if show_now_line:
        legend_items.append({'line_color': NOW_LINE_COLOR, 'label': 'Now', 'dashed': True})
    rows, row, row_w = [], [], 0
    for s in legend_items:
        item_w = SW + 6 * SCALE + text_w(d, s['label'], F['legend'])
        add_w = item_w + (LEGEND_ITEM_GAP if row else 0)
        if row and row_w + add_w > avail_w:
            rows.append(row)
            row, row_w = [], 0
            add_w = item_w
        row.append(s)
        row_w += add_w
    if row:
        rows.append(row)

    ly = legend_top
    for row in rows:
        lx = plot_l
        for s in row:
            swatch = [(lx, ly + 8 * SCALE), (lx + SW, ly + 8 * SCALE)]
            if s.get('dashed'):
                _draw_dashed_line(d, swatch, fill=c(s['line_color']), width=4 * SCALE)
            else:
                d.line(swatch, fill=c(s['line_color']), width=4 * SCALE)
            d.text((lx + SW + 6 * SCALE, ly), s['label'], font=F['legend'], fill=c(MUTED))
            lx += SW + 6 * SCALE + text_w(d, s['label'], F['legend']) + LEGEND_ITEM_GAP
        ly += LEGEND_ROW_H
    content_bottom = ly + BOTTOM_PAD

    final = img.crop((0, 0, W, int(content_bottom))).convert('RGB')
    final = final.resize((W // SCALE, int(content_bottom) // SCALE), Image.LANCZOS)
    final.save(out_path)
    print(f'wrote {out_path}')

def draw_chart_both(out_path, *args, **kwargs):
    """Renders BOTH the light (unchanged out_path) and dark (same path with a '_dark' suffix added
    before the extension) variants of one chart in a single call - the website picks between them
    at runtime based on the page's own current theme (see fan_chart_artifact.html's loadThemedChart
    JS). The single call site per chart (replacing a bare draw_chart() call) is what let every
    existing chart-producing script pick up dark-mode support with a one-line rename rather than
    needing its own light/dark branching logic duplicated throughout."""
    draw_chart(out_path, *args, **kwargs)
    base, ext = os.path.splitext(out_path)
    draw_chart(f'{base}_dark{ext}', *args, dark=True, **kwargs)

def main():
    data = json.load(open(os.path.join(DASHBOARD_DIR, 'fan_chart_data.json')))
    anchor_eastern = to_eastern(datetime.datetime.fromisoformat(data['last_jesup_time']).astimezone(datetime.timezone.utc))
    all_points = data['points']
    nws_series = [p for p in all_points if p['source'] in ('observed', 'nws')]
    p2_series = data['points_p2_full']
    storm_peaks = data['storm_peaks']

    # When Jesup's own gauge was offline, the single live "observed" anchor point (and therefore
    # the bias correction the WHOLE NWS-based forecast is built on) came from the Harney+Monroe
    # formula instead of a real reading (build_fan_chart_data.py/build_trend_charts.jesup_with_
    # fallback) - draw_chart already colors that one point's anchor dot differently (data-driven,
    # via the point's own 'estimated' flag); this adds the explanatory legend note wherever that
    # dot actually appears. Wooley model's own series doesn't carry this flag (its own anchor is a
    # model output, not the raw Jesup reading) even though it inherits the same corrected bias.
    jesup_estimated_legend = (
        [{'line_color': ESTIMATED_COLOR, 'label': 'Current reading estimated (gauge offline, Harney+Monroe formula)'}]
        if data.get('jesup_is_estimated') else None
    )

    # Each chart is built twice: the public version (storm peaks only, same as the social card's
    # public variant) and a "_personal" version (storm peaks + the user's own property thresholds,
    # email-only - see chart_markers.py). Both share the same y-domain (expand_domain_for_peaks
    # only ever looks at storm_peaks, never the personal thresholds) so the two only ever differ in
    # which reference lines are drawn, not in axis scale.
    for suffix, extra in (('', None), ('_personal', cm.PERSONAL_THRESHOLDS)):
        draw_chart_both(os.path.join(DASHBOARD_DIR, f'chart_nws{suffix}.png'), 'NWS-based forecast',
                   [{'points': nws_series, 'line_color': NWS_LINE, 'band': True, 'label': 'NWS median'}],
                   anchor_eastern, storm_peaks=storm_peaks, extra_items=extra, legend_extra=jesup_estimated_legend)
        draw_chart_both(os.path.join(DASHBOARD_DIR, f'chart_p2{suffix}.png'), 'Wooley model',
                   [{'points': p2_series, 'line_color': P2_LINE, 'band': True, 'label': 'Wooley model median'}],
                   anchor_eastern, storm_peaks=storm_peaks, extra_items=extra)
        draw_chart_both(os.path.join(DASHBOARD_DIR, f'chart_compare{suffix}.png'), 'Compare the two forecasts',
                   [{'points': nws_series, 'line_color': NWS_LINE, 'band': True, 'label': 'NWS'},
                    {'points': p2_series, 'line_color': P2_LINE, 'band': True, 'label': 'Wooley model'}],
                   anchor_eastern, storm_peaks=storm_peaks, extra_items=extra, legend_extra=jesup_estimated_legend)

if __name__ == '__main__':
    main()
