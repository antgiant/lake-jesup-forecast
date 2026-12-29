"""Renders the Lake Jesup NWS forecast share card as an actual PNG (not HTML) - sharing a full
HTML page on social media is impractical, per explicit user request. Pure Pillow, no browser/
headless-render dependency. Fonts are Barlow Condensed (display) + Barlow (body), the same pair
the HTML version used, fetched once via fetch_fonts.py and cached in fonts/.

Design: full-bleed navy header/footer bands, white body, hard edges (no rounded "SaaS card" look -
matches real NWS/agency bulletin and local-news weather-graphic conventions, not a generic AI
template). Colors are the same validated-for-contrast/CVD set used throughout this project
(validate_palette.py) - see AGENTS.md for the validation record; nothing new here needs
re-validating since the hex values are unchanged from the HTML version.

Rendered at 2x internal resolution then downsampled (LANCZOS) for crisp text/lines on high-DPI
phone screens.
"""
import json, datetime, os, sys

# This step's input/output JSON and PNGs all live in the sibling dashboard/ checkout, not this
# forecast/ repo - anchored to this script's own location.
DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dashboard')
from PIL import Image, ImageDraw, ImageFont
import build_email_charts as bec
import chart_markers as cm

# Email-only variant adds the user's own property thresholds, shown only when within the plotted
# range, same as a historical storm peak - see chart_markers.py (the single source of truth for
# this, shared with build_email_charts.py's charts so the two can never drift apart). Never drawn
# on the public social_graphic.png (shared outside this project) - property-specific flood
# thresholds are private, not for a public share card.
PERSONAL_THRESHOLDS = cm.PERSONAL_THRESHOLDS
PERSONAL_COLOR = cm.PERSONAL_COLOR

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
# Mirrors build_social_graphic_data.py's own 'nws'/'personal2' CLI arg - reads that script's
# matching output file (same suffix convention) so the two always stay paired within one run.
_forced_model = sys.argv[1] if len(sys.argv) > 1 else 'personal2'
assert _forced_model in ('nws', 'personal2'), f'unknown model {_forced_model!r}'
_out_suffix = '' if _forced_model == 'personal2' else '_nws'

data = json.load(open(os.path.join(DASHBOARD_DIR, f'social_graphic_data{_out_suffix}.json')))
points = data['points']
# Live model selection (build_social_graphic_data.py) - per explicit user request, the forecast
# source is re-evaluated every cycle against the CURRENT event's own real accuracy, not fixed to
# NWS. `fcst_pts`/labels/footnote/band all key off this - never mix a band or label from the
# model that ISN'T currently active (a real bug risk this file's own hardcoded 'nws' filter would
# have hit silently the first time personal2 became active, caught before shipping).
active_model = data.get('active_model', 'nws')
MODEL_LABEL = {'nws': 'NWS', 'personal2': 'Wooley model'}[active_model]
# Real bug, user-caught: the median forecast line (and its peak label) were always drawn in a
# single hardcoded NAVY regardless of active_model, so the NWS-forced and Wooley-model-forced
# social cards were visually indistinguishable by color alone - the dataviz palette's own
# NWS_LINE/P2_LINE slots (see build_email_charts.py, already used consistently everywhere else:
# the compare chart, the web dashboard) were sitting right there unused. Fixed to key off
# active_model the same way every other per-model color choice in this project already does.
MODEL_COLOR = {'nws': bec.NWS_LINE, 'personal2': bec.P2_LINE}[active_model]
fcst_pts = [p for p in points if p['source'] == active_model]
# 'observed' now covers BOTH the ~12h real trailing history AND the current-moment anchor (see
# build_social_graphic_data.py) - sorted oldest-first so `obs_pts[-1]` is always the current
# reading, which is what every existing "current level"/anchor use of `observed` below still
# expects (the trailing history is additive, drawn separately - see median_line below).
obs_pts = sorted([p for p in points if p['source'] == 'observed'], key=lambda p: p['days_ahead'])
observed = obs_pts[-1]
# Peak comes from true_peak (build_social_graphic_data.py), NOT max(nws_pts+obs_pts) over this
# file's own short `points` - a second real bug, caught live: obs_pts only covers ~1.5 days of
# trailing context (by design, just enough for the chart to show recent visual trend), but this
# basin's floods resolve over days - the TRUE recent high can easily sit outside that window
# entirely. Live example: the ~1.5-day window's own max was 9.165 ft, confidently reported as "the
# peak" - but the real recent high, 9.231 ft (a full inch higher, rounds to a different displayed
# number), sat 3+ days earlier. true_peak searches a real 14-day window specifically for this (see
# its own docstring) - `points`/obs_pts/nws_pts keep their short window unchanged for the chart's
# own visual trend line, which is a separate, legitimate, intentionally-narrower concern.
peak = data['true_peak']
peak_already_observed = peak['source'] == 'observed'
# true_peak can legitimately fall outside this chart's own plotted x-domain (the Dec-1 example
# above would be off the left edge of a chart whose visible window only starts ~1.5 days back) -
# guarded where the on-curve peak marker is drawn below (search `peak_in_plot_range`), rather than
# letting X() silently compute a pixel position off the visible plot.
storm_peaks = data['storm_peaks']
y_min, y_max = data['y_min'], data['y_max']
# Previous-forecast overlay (build_social_graphic_data.py) - per explicit user request, lets a
# viewer see at a glance how last cycle's forecast compares to what actually happened since.
# Already filtered to the now-past portion within this chart's own visible trailing window - empty
# whenever there's nothing to overlay yet (first run, a long dormancy, or no new issuance since
# last cycle), same quiet-skip convention as everywhere else in this project.
previous_forecast = data.get('previous_forecast', [])
previous_forecast_issued = data.get('previous_forecast_issued')
PREV_FORECAST_COLOR = (140, 140, 140)  # muted gray - distinct from every color already on this
                                        # card (navy forecast, ink real data, amber estimated, blue
                                        # bands) and from the dataviz palette's other reserved
                                        # slots (NWS_LINE blue, P2_LINE orange, NOW_LINE teal) -
                                        # "faded/old" reads correctly for a superseded forecast.

def parse_dt(s):
    return datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))

def to_eastern(dt_utc):
    """DST-aware UTC -> US Eastern shift (same logic as flood_alert_standalone.py's to_eastern) -
    every source timestamp here (NWS issuedTime, this script's own generated_at, forecast
    validTimes) is UTC; without this conversion, dates/times displayed on the card were silently
    just the raw UTC clock digits mislabeled as if local - e.g. a 02:01 UTC issue time rendered as
    "2:01 am" when it's actually 9:01 pm Eastern the previous evening."""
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

anchor_dt = parse_dt(observed['date'])
peak_dt = parse_dt(peak['date'])
active_model_issued_dt = parse_dt(data['active_model_issued'])
generated_dt = parse_dt(data['generated_at'])

def ft_in(value_ft):
    """'8 FT 3 IN' - whole feet and inches, rounded, with carry handled."""
    total_in = round(value_ft * 12)
    f, i = divmod(total_in, 12)
    return f'{f} FT {i} IN'

def _format_delta_inches(total_in):
    """Compact delta format from a whole-inch count already computed: '4 IN' or '1 FT 4 IN'."""
    if total_in < 12:
        return f'{total_in} IN'
    f, i = divmod(total_in, 12)
    return f'{f} FT {i} IN' if i else f'{f} FT'

def delta_in(value_ft):
    return _format_delta_inches(round(value_ft * 12))

def fmt_date(dt_utc):
    dt = to_eastern(dt_utc)
    return f"{dt.strftime('%a')} {dt.month}/{dt.day} @ {_compact_time(dt)}"

def _compact_time(dt):
    h = dt.hour
    ampm = 'pm' if h >= 12 else 'am'
    h = h % 12
    if h == 0: h = 12
    return f'{h} {ampm}' if dt.minute == 0 else f'{h}:{dt.minute:02d} {ampm}'

# "Rise remaining" must answer a FORWARD-looking question - does the NWS forecast itself still
# predict more rise ahead from here? - so, unlike the hero hero `peak` above (which deliberately
# also searches the real/trailing-history points, so the big number can never understate an
# already-recorded high), this uses the forecast series ONLY, same as SOCIAL_CARD_SPEC.md always
# specified. Caught live: whenever the trailing-history's own past high (e.g. a reading from before
# a brief gauge outage) sat just above the CURRENT level while the forecast was already clearly
# declining, the combined `peak` from above would still be that past historical point, and
# `rise_remaining = peak - observed` came out slightly positive - so the card said "RISE REMAINING:
# 1 IN" over a chart whose own median line was visibly sloping straight down. A rise that's already
# behind us (peak_already_observed) was never a real "amount left to go" - what's actually left to
# rise, if anything, can only come from a still-ahead forecast point.
future_peak = max(fcst_pts, key=lambda p: p['median']) if fcst_pts else None
rise_remaining = (future_peak['median'] - observed['median']) if future_peak is not None else -1.0
# The DISPLAYED magnitude is computed from the SAME already-rounded whole-inch totals the hero/
# current-level numbers show, not an independent rounding of the raw decimal gap - otherwise two
# individually-correct roundings (e.g. peak rounds UP to the nearest inch, current rounds DOWN) can
# silently disagree with their own displayed difference (a reader doing "peak minus current" by
# hand on the two numbers actually shown would get a different answer than this stat).
peak_total_in = round(peak['median'] * 12)
obs_total_in = round(observed['median'] * 12)
rise_remaining_in = (round(future_peak['median'] * 12) - obs_total_in) if future_peak is not None else -1

# But WHICH BRANCH to take (still rising vs. at/past the peak) must be decided from the raw,
# unrounded `rise_remaining`, not `rise_remaining_in` - caught live: a user saw "HOLDING STEADY"
# on a card whose own chart was visibly still sloping upward from the current-level dot to the
# peak. Cause: the real gap was 0.044 ft (~0.5 in) - genuinely still rising, and visible as a
# clear slope on the chart's own zoomed-in y-axis - but rounded away to 0 inches because peak and
# current both happened to round to the SAME displayed whole-inch total (8 FT 11 IN each). Using
# the rounded difference to CHOOSE the branch meant a real, chart-visible rise got relabeled
# "flat." RISE_EPSILON_FT (~1/4 inch) guards only against true floating-point noise, not against
# small-but-real rises - any genuine rise this size or larger now takes the "still rising" branch,
# falling back to "< 1 IN" for the displayed magnitude on the rare occasion it rounds to 0 anyway.
RISE_EPSILON_FT = 0.02

# Near-term trend (~24h out), used only when rise_remaining_in <= 0 (at/past the forecast's own
# whole-window peak) to tell "genuinely declining right now" apart from "sitting at/near the peak,
# not yet declining" - comparing only against the single GLOBAL peak conflated these two very
# different situations. Caught live: a user saw "TREND: RECEDING" on a card whose own chart showed
# the median line still flat for days before any real decline started (current level exactly
# equaled the displayed peak, both 8 FT 11 IN) - "receding" is not what a reader checking today's
# card would call that. Picks the first forecast point at least 18h out (not exactly 24h - NWS
# points land on a 6-hourly grid, not necessarily exactly one day later) and compares its already-
# rounded whole-inch total against the current level's, same rounding discipline as
# rise_remaining_in above for the same reason (two individually-correct roundings can disagree
# with their own displayed difference).
_near_term_candidates = [p for p in fcst_pts if parse_dt(p['date']) >= anchor_dt + datetime.timedelta(hours=18)]
_near_term = _near_term_candidates[0] if _near_term_candidates else None
receding_now = _near_term is not None and round(_near_term['median'] * 12) < obs_total_in

# ---------------------------------------------------------------------------
# Canvas / style
# ---------------------------------------------------------------------------
SCALE = 2
W = 1080 * SCALE
PAD_X = 56 * SCALE

NAVY = (11, 46, 82)
WHITE = (255, 255, 255)
INK = (11, 11, 11)
MUTED = (90, 89, 84)
RULE = (215, 210, 199)
PAPER = (252, 252, 251)
# Real bug, same class as the median-line/peak-label fix above: these were a single hardcoded blue
# pair regardless of active_model, so a Wooley-model-forced social card showed its uncertainty band
# in NWS's own blue - the two cards were only distinguishable by the median line's color, not the
# band. Orange pair derived at roughly the same blend-against-white weight as the existing blue
# pair (outer ~0.3, inner ~0.7 of P2_LINE over white) rather than reusing the website's own
# --band-05-p2/--band-25-p2 CSS hex directly - those were tuned for a browser's CSS background, a
# lighter touch than this card's flat Pillow fill wants at the same visual weight as its blue pair.
BAND_OUTER = {'nws': (183, 211, 246), 'personal2': (250, 217, 204)}[active_model]
BAND_INNER = {'nws': (85, 152, 231), 'personal2': (241, 149, 113)}[active_model]
ESTIMATED = (168, 124, 24)  # muted amber - matches build_trend_charts.ESTIMATED_COLOR (same hex,
                            # duplicated rather than imported - this file has no other dependency
                            # on that module and the value is a simple constant, same small-
                            # independent-copy convention used throughout this project) - Jesup
                            # readings estimated via the Harney+Monroe formula while its own gauge
                            # is offline, never blended into the real INK trailing line/dot.

F = {
    'kicker': ImageFont.truetype('fonts/BarlowCondensed-Bold.ttf', 30*SCALE),
    'place': ImageFont.truetype('fonts/BarlowCondensed-ExtraBold.ttf', 64*SCALE),
    'herolabel': ImageFont.truetype('fonts/BarlowCondensed-Bold.ttf', 30*SCALE),
    'heroval': ImageFont.truetype('fonts/BarlowCondensed-ExtraBold.ttf', 150*SCALE),
    'herowhen': ImageFont.truetype('fonts/Barlow-SemiBold.ttf', 32*SCALE),
    'substat_label': ImageFont.truetype('fonts/BarlowCondensed-Bold.ttf', 24*SCALE),
    'substat_val': ImageFont.truetype('fonts/BarlowCondensed-ExtraBold.ttf', 40*SCALE),
    'axis': ImageFont.truetype('fonts/Barlow-SemiBold.ttf', 32*SCALE),
    'axis_sub': ImageFont.truetype('fonts/Barlow-Regular.ttf', 25*SCALE),
    'tag': ImageFont.truetype('fonts/BarlowCondensed-Bold.ttf', 24*SCALE),
    'peaklabel': ImageFont.truetype('fonts/BarlowCondensed-ExtraBold.ttf', 30*SCALE),
    'legend': ImageFont.truetype('fonts/Barlow-SemiBold.ttf', 23*SCALE),
    'foot': ImageFont.truetype('fonts/Barlow-Regular.ttf', 23*SCALE),
}

def text_w(draw, s, font):
    return draw.textbbox((0, 0), s, font=font)[2]

def wrap_runs(draw, runs, max_w):
    """runs: list of (text, font, bold). Wraps into lines, each a list of (text, font) spans,
    splitting on spaces; a run's bold flag just selects which font was passed in already."""
    words = []
    for text, font in runs:
        for w in text.split(' '):
            if w:
                words.append((w, font))
    lines, cur, cur_w = [], [], 0
    space_w = text_w(draw, ' ', words[0][1]) if words else 0
    for word, font in words:
        ww = text_w(draw, word, font)
        if cur and cur_w + space_w + ww > max_w:
            lines.append(cur)
            cur, cur_w = [], 0
        if cur:
            cur_w += space_w
        cur.append((word, font))
        cur_w += ww
    if cur:
        lines.append(cur)
    return lines

def draw_wrapped(draw, lines, x, y, line_h, color, align='left', max_w=None):
    for line in lines:
        if align == 'left':
            cx = x
            for word, font in line:
                draw.text((cx, y), word, font=font, fill=color)
                cx += text_w(draw, word + ' ', font)
        y += line_h
    return y

# ---------------------------------------------------------------------------
# Pass 1: draw onto a tall scratch canvas, tracking a y-cursor (content-driven height -
# no fixed aspect ratio, no leftover whitespace).
# ---------------------------------------------------------------------------
SCRATCH_H = 2600 * SCALE
img = Image.new('RGB', (W, SCRATCH_H), PAPER)
d = ImageDraw.Draw(img)
y = 0

# ── header band ──
head_pad_t, head_pad_b, head_gap = 28*SCALE, 22*SCALE, 4*SCALE
kicker = 'ST. JOHNS RIVER FORECAST'
place = 'LAKE JESUP, FL'
head_h = head_pad_t + (F['kicker'].size) + head_gap + (F['place'].size) + head_pad_b
d.rectangle([0, 0, W, head_h], fill=NAVY)
d.text((PAD_X, head_pad_t), kicker, font=F['kicker'], fill=(255, 255, 255, 200))
d.text((PAD_X, head_pad_t + F['kicker'].size + head_gap), place, font=F['place'], fill=WHITE)
y = head_h

# ── hero stat ──
hero_pad_t = 26*SCALE
# A peak that's technically still a future NWS point can still be practically meaningless - e.g.
# current 9.082 ft, "peak" 9.100 ft six hours out, then a sustained decline to 8.751 ft: an 0.018 ft
# (~0.2 in) wobble, itself BELOW this file's own RISE_EPSILON_FT (~1/4 in, defined above - the
# threshold already established here for "not a real rise"), immediately swamped by a drop over
# 15x its size.
#
# When the lake is practically at/past its peak, the HERO number itself switches to CURRENT LEVEL
# instead - that's the actionable, relevant number once the real story is "receding", not "here's
# a number that already happened (or is about to, trivially)". The true peak moves to a SUBSTAT
# instead (swapping roles with CURRENT LEVEL below) rather than disappearing - two earlier, both
# wrong, attempts got caught live: (1) keeping "peak" as the hero label but swapping its displayed
# VALUE down to current understated the true historical high whenever an EARLIER, higher observed
# point existed (lake already crested before "now") - exactly the bug this file's `peak = max(
# nws_pts + obs_pts, ...)` construction was built to prevent; (2) keeping the true peak value as
# hero but just relabeling it "SO FAR" still headlined a backward-looking number as if it were the
# main event when the real news is what the lake is doing RIGHT NOW. Swapping which STAT is the
# hero, while always showing the TRUE un-understated peak value somewhere, fixes both.
peak_practically_past = peak_already_observed or rise_remaining <= RISE_EPSILON_FT
if peak_practically_past:
    hero_label = 'CURRENT LEVEL (ESTIMATED)' if observed.get('estimated') else 'CURRENT LEVEL'
    hero_when_verb = 'As of'
    hero_total_in, hero_dt = obs_total_in, anchor_dt
else:
    hero_label, hero_when_verb = f'PROJECTED PEAK LEVEL ({MODEL_LABEL.upper()} FORECAST)', 'Projected around'
    hero_total_in, hero_dt = peak_total_in, peak_dt
d.text((PAD_X, y+hero_pad_t), hero_label, font=F['herolabel'], fill=MUTED)
y2 = y + hero_pad_t + F['herolabel'].size + 6*SCALE
hero_ft, hero_in = divmod(hero_total_in, 12)
val_text = f'{hero_ft} FT {hero_in} IN'
bbox = d.textbbox((PAD_X, y2), val_text, font=F['heroval'])
d.text((PAD_X, y2), val_text, font=F['heroval'], fill=INK)
y3 = bbox[3] + 2*SCALE
d.text((PAD_X, y3), f'{hero_when_verb} {fmt_date(hero_dt)}', font=F['herowhen'], fill=MUTED)
y4 = y3 + F['herowhen'].size + 18*SCALE

# left/right sub-stats, side by side - right is always TREND/RISE REMAINING; left swaps between
# CURRENT LEVEL and PEAK SO FAR depending on which one ISN'T already the hero (see above).
substat_y = y4
col2_x = PAD_X + (W - 2*PAD_X)//2
if rise_remaining > RISE_EPSILON_FT:
    rise_label = 'RISE REMAINING'
    rise_val = _format_delta_inches(rise_remaining_in) if rise_remaining_in > 0 else '< 1 IN'
elif receding_now:
    rise_label, rise_val = 'TREND', 'RECEDING'
else:
    rise_label, rise_val = 'TREND', 'HOLDING STEADY'
if peak_practically_past:
    left_label = 'PEAK SO FAR (ESTIMATED)' if peak.get('estimated') else 'PEAK SO FAR (OBSERVED)'
    left_total_in, left_color = peak_total_in, (ESTIMATED if peak.get('estimated') else INK)
else:
    left_label = 'CURRENT LEVEL (ESTIMATED)' if observed.get('estimated') else 'CURRENT LEVEL'
    left_total_in, left_color = obs_total_in, (ESTIMATED if observed.get('estimated') else INK)
d.text((PAD_X, substat_y), left_label, font=F['substat_label'], fill=MUTED)
d.text((col2_x, substat_y), rise_label, font=F['substat_label'], fill=MUTED)
substat_y2 = substat_y + F['substat_label'].size + 4*SCALE
left_ft, left_in = divmod(left_total_in, 12)
d.text((PAD_X, substat_y2), f'{left_ft} FT {left_in} IN', font=F['substat_val'], fill=left_color)
d.text((col2_x, substat_y2), rise_val, font=F['substat_val'], fill=NAVY)
y = substat_y2 + F['substat_val'].size + 22*SCALE
# Flood-stage row (the outlook is None - so no row - while the lake is still rising toward its crest).
try:
    import flood_stage_outlook as _fso
    _fo = json.load(open(os.path.join(DASHBOARD_DIR, 'fan_chart_data.json'))).get('flood_outlook')
    _flood_row = _fso.card_line(_fo) if _forced_model == 'personal2' else None  # the outlook is Wooley-model based, so not on the NWS-forced card
except Exception:
    _flood_row = None
if _flood_row:
    d.text((PAD_X, y - 4*SCALE), _flood_row[0], font=F['substat_label'], fill=MUTED)
    d.text((PAD_X, y - 4*SCALE + F['substat_label'].size + 4*SCALE), _flood_row[1], font=F['substat_val'], fill=NAVY)
    y = y - 4*SCALE + F['substat_label'].size + 4*SCALE + F['substat_val'].size + 22*SCALE
d.line([(0, y), (W, y)], fill=NAVY, width=4*SCALE)

# ── chart section ──
# No section title here: an earlier draft said "10-Day Outlook", which was simply false (NWS's
# own deterministic horizon is whatever it actually is at fetch time, usually under 5 days) - per
# explicit user instruction, removed rather than just corrected, since the chart's own x-axis
# dates already show exactly what span it covers without needing a headline claim at all.
chart_top = y + 22*SCALE
CHART_H = 760*SCALE
chart_bottom = chart_top + CHART_H
M_TOP, M_BOT = 20*SCALE, 100*SCALE

# Y-axis labels in feet+inches (consistent with every other number on this card) are much wider
# than decimal feet ("8 FT 3 IN" vs "8.3") - measure them first and size the left margin to fit,
# rather than a fixed guess that was tuned for the old, narrower decimal labels. Tick selection
# and labeling (cm.nice_y_ticks/cm.ft_in_tick) are shared with build_email_charts.py's charts so
# the axis convention - including the inches precision, which varies with how zoomed-in the
# y-domain is - can never drift between them; see chart_markers.py for the full story.
Y_TICKS, Y_DECIMALS = cm.nice_y_ticks(y_min, y_max)
y_tick_labels = [cm.ft_in_tick(v, Y_DECIMALS) for v in Y_TICKS]
max_label_w = max(text_w(d, lbl, F['axis']) for lbl in y_tick_labels)

plot_l, plot_r = PAD_X + max_label_w + 32*SCALE, W - PAD_X
plot_t, plot_b = chart_top + M_TOP, chart_bottom - M_BOT
plot_w, plot_h = plot_r - plot_l, plot_b - plot_t

all_days = [p['days_ahead'] for p in points]
min_days, max_days = min(0, *all_days), max(all_days)
span = (max_days - min_days) or 1

def X(days): return plot_l + (days - min_days) / span * plot_w
def Y(val): return plot_t + plot_h - (val - y_min) / (y_max - y_min) * plot_h

# gridlines + y-axis
for v, label in zip(Y_TICKS, y_tick_labels):
    yy = Y(v)
    d.line([(plot_l, yy), (plot_r, yy)], fill=RULE, width=2*SCALE)
    tw = text_w(d, label, F['axis'])
    d.text((plot_l - 20*SCALE - tw, yy - F['axis'].size//2), label, font=F['axis'], fill=MUTED)

# Ticks at actual Eastern-time MIDNIGHTS, via build_email_charts.compute_x_ticks - the same
# uniform-day-step algorithm build_jeffrey_predictor.py/build_trend_charts.py already use (fixed
# there after a greedy per-label collision check produced visibly uneven spacing; this card used to
# carry its own independent copy of that same greedy approach, which had never gotten the fix and
# so kept reproducing the identical bug - see compute_x_ticks's own docstring for the full
# writeup). font_axis/font_axis_sub/scale are passed explicitly since this card has its own fonts
# and never shared build_email_charts's F/SCALE the way build_trend_charts.py does.
anchor_eastern = to_eastern(anchor_dt)
for xx, wd, sub, tw, tw2 in bec.compute_x_ticks(d, X, min_days, max_days, anchor_eastern,
                                                 show_backward_ticks=True, font_axis=F['axis'],
                                                 font_axis_sub=F['axis_sub'], scale=SCALE):
    d.line([(xx, plot_t), (xx, plot_b)], fill=RULE, width=2*SCALE)
    d.text((xx - tw/2, plot_b + 18*SCALE), wd, font=F['axis'], fill=MUTED)
    d.text((xx - tw2/2, plot_b + 18*SCALE + F['axis'].size + 6*SCALE), sub, font=F['axis_sub'], fill=MUTED)

# "Now" reference line - same NOW_LINE_COLOR/dashed convention as build_email_charts.draw_chart's
# own show_now_line (reusing its private dash helper directly rather than a second copy, since this
# card already shares its SCALE=2 convention).
now_x = X(0.0)
bec._draw_dashed_line(d, [(now_x, plot_t), (now_x, plot_b)], fill=bec.NOW_LINE_COLOR, width=3*SCALE)

# percentile bands - ALWAYS from fcst_pts (the currently-active model's own points only); each
# point's own p05/p25/p75/p95 fields already come from the right source (NWS's real HEFS ensemble
# when active_model=='nws', Personal 2.0's own validated per-horizon RMSE curve when 'personal2' -
# see build_fan_chart_data.py) - never mix a band from the model that ISN'T currently shown.
outer_poly = [(X(p['days_ahead']), Y(p['p95'])) for p in fcst_pts] + \
             [(X(p['days_ahead']), Y(p['p05'])) for p in reversed(fcst_pts)]
inner_poly = [(X(p['days_ahead']), Y(p['p75'])) for p in fcst_pts] + \
             [(X(p['days_ahead']), Y(p['p25'])) for p in reversed(fcst_pts)]
d.polygon(outer_poly, fill=BAND_OUTER)
d.polygon(inner_poly, fill=BAND_INNER)

# Previous-forecast overlay - drawn BEFORE (underneath) the real/current lines below, so those
# stay fully prominent on top; this is a faded reference line, not the main story. Dashed, same
# visual language as the "now" line and the Jeffrey predictor's "projected" line, so a dashed line
# reads consistently as "not the live/actual data" across every chart in this project.
if previous_forecast:
    prev_line = [(X(p['days_ahead']), Y(p['median'])) for p in previous_forecast]
    bec._draw_dashed_line(d, prev_line, fill=PREV_FORECAST_COLOR, width=5*SCALE)

# Real trailing history (~12h, see build_social_graphic_data.py), drawn in INK - distinct from the
# forecast's NAVY so a reader can tell "what actually happened" from "what's predicted" at a
# glance, same two-color split the correction charts already use (real data vs. forecast), just
# with this card's own existing palette instead of introducing a third color. Shares its last
# point with the forecast line's first (both are `observed`, the current anchor), so the two
# segments always meet with no visible gap or color jump mid-line.
#
# Split further into real vs. ESTIMATED (Jesup gauge offline, Harney+Monroe formula) - per explicit
# user request, drawn in its own color, never blended into the real INK line. Drawn as ONE
# continuous line (obs_pts is already chronological, each point carrying its own 'estimated' flag),
# colored per-SEGMENT - NOT as two pre-split lists re-stitched with a prepended "last real point"
# anchor. That older approach (still used by data_store.split_estimated() before it was removed,
# and briefly duplicated here) only ever worked when there was exactly one trailing estimated run:
# once a single trailing-history window could contain more than one separate run (e.g. a past
# gauge-offline stretch AND a currently-ongoing one), the prepended anchor was always the single
# GLOBAL last real point - out of chronological order relative to an EARLIER run - which drew a
# line backward across most of the chart, plus another spurious connector between the two
# estimated runs straight across the genuinely-real data in between. Caught live: looked like three
# overlapping scribbled lines through the estimated section instead of one clean color change.
for p0, p1 in zip(obs_pts, obs_pts[1:]):
    xy = [(X(p0['days_ahead']), Y(p0['median'])), (X(p1['days_ahead']), Y(p1['median']))]
    color = ESTIMATED if (p0.get('estimated') or p1.get('estimated')) else INK
    d.line(xy, fill=color, width=6*SCALE, joint='curve')

median_line = [(X(observed['days_ahead']), Y(observed['median']))] + \
              [(X(p['days_ahead']), Y(p['median'])) for p in fcst_pts]
d.line(median_line, fill=MODEL_COLOR, width=6*SCALE, joint='curve')
ox, oy = X(observed['days_ahead']), Y(observed['median'])
anchor_fill = ESTIMATED if observed.get('estimated') else INK
d.ellipse([ox-11*SCALE, oy-11*SCALE, ox+11*SCALE, oy+11*SCALE], fill=anchor_fill, outline=PAPER, width=4*SCALE)

# Everything above this point (header/hero/chart/band/median-line) is identical between the
# public card and the email-only "personal" variant - drawn ONCE, then each variant continues on
# its own copy from here, so the two can never drift apart except in the one documented way
# (the personal variant's extra threshold reference lines).
def finish_and_save(img, d, extra_items, out_path):
    # reference lines - EVERY historical peak (and, for the personal variant, every property
    # threshold) that falls within the plotted y-domain gets one, not just whichever one happens
    # to sit exactly at the axis edge (build_social_graphic_data.py only EXPANDS the domain to
    # pull in the single nearest peak on each side, but that's a decision about how far to extend
    # the axis, not about which in-range peaks are worth labeling - a peak that ends up inside the
    # range for some other reason, e.g. Ian sitting below an already-tall current forecast's own
    # y_max, was being silently dropped even though it's clearly visible on the plotted axis).
    # Storms and thresholds are stacked together (sorted by value) so the two kinds never overlap
    # each other either.
    combined = list(reversed(cm.in_range_markers(y_min, y_max, storm_peaks, extra_items)))
    TAG_GAP = 6 * SCALE
    next_top = plot_t  # tags stack top-to-bottom without overlapping each other
    for value, label_text, color in combined:
        yy = Y(value)
        for seg_x in range(int(plot_l), int(plot_r), 18*SCALE):
            d.line([(seg_x, yy), (min(seg_x+10*SCALE, plot_r), yy)], fill=color, width=3*SCALE)
        label = f"{label_text} · {ft_in(value)}"
        tw = text_w(d, label, F['tag'])
        tag_w, tag_h = tw + 28*SCALE, 46*SCALE
        tag_x = plot_r - tag_w
        # Prefer the tag sitting just above its own line; pushed down if that would run off the
        # top of the plot or collide with the previous (higher-valued) item's already-placed tag.
        tag_y = max(yy - tag_h, next_top)
        tag_y = min(tag_y, plot_b - tag_h)
        next_top = tag_y + tag_h + TAG_GAP
        d.rounded_rectangle([tag_x, tag_y, tag_x+tag_w, tag_y+tag_h], radius=6*SCALE, fill=color)
        d.text((tag_x + tag_w/2 - tw/2, tag_y + (tag_h-F['tag'].size)/2 - 4*SCALE), label, font=F['tag'], fill=PAPER)

    # true_peak (see where `peak` is assigned above) can sit outside this chart's own plotted
    # x-domain - the visual trend line only covers the short trailing window, while true_peak
    # searches a real 14-day lookback to find the actual recent high. Drawing X(peak['days_ahead'])
    # unguarded in that case would place the on-curve label/line at a nonsensical off-plot pixel
    # position (or silently clip), rather than just omitting a marker that has nothing on the
    # visible curve to point at.
    if min_days <= peak['days_ahead'] <= max_days:
        peak_label = ft_in(peak['median'])
        tw = text_w(d, peak_label, F['peaklabel'])
        peak_label_color = INK if peak_already_observed else MODEL_COLOR
        d.text((X(peak['days_ahead']) - tw/2, Y(peak['median']) - F['peaklabel'].size - 14*SCALE), peak_label, font=F['peaklabel'], fill=peak_label_color)

    y = chart_bottom + 14*SCALE

    # ── legend ── (wraps onto a second row if needed - only happens when the estimated entry
    # below is present, since the first three items alone always fit on one row at this width)
    legend_items = [(BAND_OUTER, '5–95% range'), (BAND_INNER, '25–75% range'), (NAVY, f'median forecast ({MODEL_LABEL})')]
    if any(p.get('estimated') for p in obs_pts) or observed.get('estimated'):
        legend_items.append((ESTIMATED, 'estimated (gauge offline, Harney+Monroe formula)'))
    if previous_forecast:
        legend_items.append((PREV_FORECAST_COLOR, f'previous forecast (issued {fmt_date(parse_dt(previous_forecast_issued))})'))
    legend_items.append((bec.NOW_LINE_COLOR, 'now'))
    leg_y = y
    sw, sh = 26*SCALE, 18*SCALE
    lx, max_x = PAD_X, W - PAD_X
    for color, text in legend_items:
        tw = text_w(d, text, F['legend'])
        item_w = sw + 10*SCALE + tw
        if lx != PAD_X and lx + item_w > max_x:
            leg_y += sh + 14*SCALE
            lx = PAD_X
        if color == NAVY:  # a line, not a filled band - thin bar matches the median line's own look
            d.rectangle([lx, leg_y+sh//2-3*SCALE, lx+sw, leg_y+sh//2+3*SCALE], fill=color)
        else:
            d.rectangle([lx, leg_y, lx+sw, leg_y+sh], fill=color)
        d.text((lx+sw+10*SCALE, leg_y-3*SCALE), text, font=F['legend'], fill=MUTED)
        lx += item_w + 30*SCALE
    y = leg_y + sh + 20*SCALE

    # ── footer band ──
    foot_pad_t, foot_pad_b = 26*SCALE, 22*SCALE
    # Methodology text + source line are model-specific. The Wooley model is now the fixed default
    # (per explicit user decision, not a live per-event pick - active_model_reason says so), so its
    # footnote explains WHY with the real backtest numbers instead of a live-comparison sentence
    # that no longer applies. Numbers below are the 6-named-storm backtest documented in AGENTS.md
    # (compare_p2_vs_nws_during_floods.py) - update this string if that backtest is ever rerun.
    if active_model == 'personal2':
        footnote = (
            "Methodology: this is this project's own independently-built forecast model (the Wooley "
            "model), not an NWS product - a calibrated statistical model using Lake Harney's and Lake "
            "Monroe's own trends, upstream basin rainfall, Wekiva River discharge, and coastal "
            "storm-surge propagation, fit against 18+ years of historical data. The uncertainty shown "
            "comes from this model's own validated historical accuracy at each lead time. "
            "Shown by default instead of NWS's own forecast because across 6 named historical floods "
            "this model has been more accurate on average - mean error 2.03in vs NWS's 3.87in, winning "
            "head-to-head on 32 of 42 forecasts compared. NWS's own guidance is still included "
            "separately, further down. Historical storm peaks come from "
            "Lake Jesup's own height gauge readings. All height numbers in this graphic are NAVD88. "
            "Full methodology and validation: github.com/antgiant/lake-jesup-forecast. Compare against "
            "NWS's own forecast yourself: Harney water.noaa.gov/gauges/genf1 and Monroe "
            "water.noaa.gov/gauges/snff1."
        )
        source_line = f"Wooley model forecast generated {fmt_date(active_model_issued_dt)} · card generated {fmt_date(generated_dt)}"
    else:
        footnote = (
            "Methodology: NOAA's National Weather Service, via its National Water Prediction Service "
            "(Southeast River Forecast Center), issues a deterministic river forecast for Lake Harney and "
            "Lake Monroe every 6 hours (~4–5 day horizon); this is translated to Lake Jesup via an "
            "unofficial calibrated regression equation, and the uncertainty shown is the combination of "
            "the NWS's HEFS ensemble uncertainty and the regression equation's own uncertainty. This "
            "project also runs its own independent forecast model (the Wooley model, shown by default "
            "elsewhere in this report), shown here instead for direct comparison against NWS's own "
            "official guidance. Full methodology and validation: github.com/antgiant/lake-jesup-forecast. "
            "Historical storm peaks come from Lake Jesup's own height gauge readings. All height numbers "
            "in this graphic are NAVD88. See the live NWS forecast yourself: Harney water.noaa.gov/gauges/"
            "genf1 and Monroe water.noaa.gov/gauges/snff1."
        )
        source_line = f"NWS guidance issued {fmt_date(active_model_issued_dt)} · generated {fmt_date(generated_dt)}"

    foot_max_w = W - 2*PAD_X
    foot_lines = wrap_runs(d, [(footnote, F['foot'])], foot_max_w)
    foot_line_h = F['foot'].size + 10*SCALE
    foot_text_h = len(foot_lines) * foot_line_h
    foot_h = foot_pad_t + foot_text_h + 16*SCALE + F['foot'].size + foot_pad_b

    d.rectangle([0, y, W, y+foot_h], fill=NAVY)
    draw_wrapped(d, foot_lines, PAD_X, y+foot_pad_t, foot_line_h, (235, 237, 241))
    d.text((PAD_X, y+foot_pad_t+foot_text_h+16*SCALE), source_line, font=F['foot'], fill=(190, 198, 212))
    y = y + foot_h

    # Crop to actual content height, downsample for crisp anti-aliasing
    final = img.crop((0, 0, W, int(y)))
    final = final.resize((W//SCALE, int(y)//SCALE), Image.LANCZOS)
    final.save(out_path)
    print(f'wrote {out_path}: {final.width}x{final.height}')

img_public = img.copy()
finish_and_save(img_public, ImageDraw.Draw(img_public), [], os.path.join(DASHBOARD_DIR, f'social_graphic{_out_suffix}.png'))
img_personal = img.copy()
finish_and_save(img_personal, ImageDraw.Draw(img_personal), PERSONAL_THRESHOLDS, os.path.join(DASHBOARD_DIR, f'social_graphic_personal{_out_suffix}.png'))

print(f'peak={peak["median"]:.3f}ft ({ft_in(peak["median"])}), observed={observed["median"]:.3f}ft ({ft_in(observed["median"])}), rise_remaining={rise_remaining:.3f}ft ({rise_val})')
