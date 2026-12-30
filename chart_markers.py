"""Shared reference-line logic (historical Jesup storm peaks + the user's own property thresholds)
used by every chart that plots Lake Jesup levels - the social card (build_social_graphic_image.py)
and the NWS/Wooley model/Compare charts (build_email_charts.py) - so "which floods/thresholds get a
line" can never drift between charts that appear side by side in the same email. Storm peaks are
public (shown everywhere); PERSONAL_THRESHOLDS are private and only ever drawn on the
email-only "personal" variant of a chart, never the publicly-shareable one.

NOT used by the Harney/Monroe correction charts (build_correction_charts.py) - those plot raw
gauge stage, a different axis these Jesup-level thresholds don't belong on. The y-axis tick
helpers below (nice_y_ticks/ft_in_tick) are a separate concern from the above and ARE used by
every chart this project draws, correction charts included - any feet-denominated axis benefits
from nice feet+inches ticks, regardless of what the axis actually measures.

Pulls PERSONAL_THRESHOLDS' values from flood_alert_standalone_long.py, not flood_alert.py -
flood_alert.py/flood_alert_standalone.py were retired 2026-11-29 (archived, no longer run) and
flood_alert_standalone_long.py is the sole remaining source of truth for these property
elevations.
"""
import datetime, math
import flood_alert_standalone_long as fa
import data_store as ds

PERSONAL_THRESHOLDS = [
    {'label': 'Shed contact', 'value': fa.SHED_FT},
    {'label': 'Water meter', 'value': fa.WATER_METER_FT},
    {'label': 'Well pump electric', 'value': fa.WELL_PUMP_FT},
    {'label': 'Garage entry', 'value': fa.GARAGE_FT},
    {'label': 'Back porch entry', 'value': fa.BACK_PORCH_FT},
    {'label': 'House entry', 'value': fa.HOUSE_FT},
]
if fa.BACK_PORCH_AC_FT is not None:
    PERSONAL_THRESHOLDS.append({'label': 'Back porch A/C', 'value': fa.BACK_PORCH_AC_FT})
if fa.SEPTIC_TANK_FT is not None:
    PERSONAL_THRESHOLDS.append({'label': 'Septic tank', 'value': fa.SEPTIC_TANK_FT})
PERSONAL_THRESHOLDS.sort(key=lambda it: it['value'])
PERSONAL_COLOR = (140, 24, 24)
STORM_COLOR = (11, 11, 11)  # matches the social card's INK

def expand_domain_for_peaks(y_min, y_max, storm_peaks):
    """Same formula build_social_graphic_data.py uses: stretch the y-domain (capped at 0.6x its
    own natural span, 1 ft absolute ceiling) to pull in the single nearest historical peak on each
    side if one is just outside the natural range - a decision about axis extent, not about which
    in-range peaks get a line (that's in_range_markers, below). Personal thresholds never affect
    this - the axis extent must be identical between the public and personal variants of a chart,
    only which lines get drawn inside it differs."""
    nat_span = y_max - y_min
    cap = min(1.0, 0.6 * nat_span) if nat_span > 0 else 1.0
    below = [sp['value'] for sp in storm_peaks if y_min - cap <= sp['value'] < y_min]
    above = [sp['value'] for sp in storm_peaks if y_max < sp['value'] <= y_max + cap]
    if below:
        y_min = min(below)
    if above:
        y_max = max(above)
    return y_min, y_max

def in_range_markers(y_min, y_max, storm_peaks, extra_items=()):
    """Every storm peak (always) plus every extra_item (pass PERSONAL_THRESHOLDS for the personal
    variant, or () / None for the public one) whose value falls within [y_min, y_max] - sorted
    highest-to-lowest for top-to-bottom tag stacking. Each entry: (value, LABEL, color)."""
    items = [(sp['value'], sp['label'].upper(), STORM_COLOR) for sp in storm_peaks] + \
            [(it['value'], it['label'].upper(), PERSONAL_COLOR) for it in (extra_items or ())]
    return sorted((v, lbl, c) for v, lbl, c in items if y_min - 0.005 <= v <= y_max + 0.005)

# ---------------------------------------------------------------------------
# Y-axis tick selection + labeling - shared by every line chart this project draws (the social
# card, build_email_charts.py's Compare/NWS/Wooley model charts, and build_correction_charts.py's
# Harney/Monroe/Wooley model correction charts) so "how the axis is scaled and labeled" can never
# drift between them, same principle PERSONAL_THRESHOLDS above applies to marker lines.
# ---------------------------------------------------------------------------
# (step_in, decimals): a candidate tick step in inches, paired with how many decimal places that
# step needs on the inches component so consecutive tick labels are never identical. At or above 1
# inch, a whole number is always exact and distinct (the original, whole-inch-only social-card
# axis). Below 1 inch - a chart zoomed into a span of a few inches or less, e.g. a correction chart
# during a quiet, barely-moving river - a whole-inch label would round several consecutive ticks to
# the same number, so the step itself must be fractional and the label needs enough decimal places
# to show it (e.g. a 0.25in step needs 2 decimals: 3.00/3.25/3.50/3.75).
NICE_Y_STEPS_IN = [
    (0.01, 2), (0.02, 2), (0.05, 2), (0.1, 1), (0.2, 1), (0.25, 2), (0.5, 1),
    (1, 0), (2, 0), (3, 0), (4, 0), (6, 0), (12, 0), (18, 0), (24, 0), (36, 0),
    (48, 0), (60, 0), (72, 0), (84, 0), (96, 0), (120, 0),
]

def nice_y_ticks(y_min, y_max, target_count=4):
    """Picks tick VALUES that land on whole 'nice' inch boundaries - feet for a wide span, down to
    hundredths of an inch for a very narrow one - instead of dividing [y_min, y_max] into
    target_count equal real-valued segments and letting each tick's label round independently
    afterward. The naive version's gridlines WERE perfectly evenly spaced in pixels, but a
    per-tick increment that isn't a whole number of inches produces a run of consecutive rounded
    labels that are NOT all the same number of inches apart, which reads as a mistake even though
    the underlying ticks truly are equally spaced (the original finding, on the social card, before
    this was generalized to every chart and given the ability to step BELOW a whole inch). Returns
    (tick_values_in_ft, decimals) - decimals is how many decimal places the chosen step needs on
    the inches component, for ft_in_tick() below to use. Doesn't necessarily hit exactly
    target_count ticks or touch y_min/y_max exactly - standard, expected tradeoffs for a
    "nice round numbers" axis in any charting library."""
    span_in = (y_max - y_min) * 12
    raw_step = span_in / target_count
    step_in, decimals = next(((s, d) for s, d in NICE_Y_STEPS_IN if s >= raw_step),
                              (math.ceil(raw_step / 12) * 12, 0))
    first_in = math.ceil(y_min * 12 / step_in - 1e-9) * step_in
    ticks_in = []
    v = first_in
    while v <= y_max * 12 + 1e-6:
        ticks_in.append(round(v, 6))
        v += step_in
    if not ticks_in:  # defensive only - every chart's own minimum y-domain padding keeps this from firing
        ticks_in = [round((y_min + y_max) / 2 * 12, 6)]
    return [v / 12 for v in ticks_in], decimals

def ft_in_tick(value_ft, decimals=0):
    """Feet+inches axis-tick label at the given inches precision - '8 FT 3 IN' (decimals=0) or
    '8 FT 3.25 IN' (decimals=2, from nice_y_ticks() above). No decimal-feet parenthetical, unlike
    email_social_card.py's ft_in_decimal() - axis labels stay compact, per explicit request.
    Rounds at the inches level using the requested precision before splitting into feet/inches
    (not rounding feet and inches independently), so a value that rounds up to a full foot of
    inches carries correctly regardless of precision."""
    total_in = round(value_ft * 12, decimals)
    f = int(total_in // 12)
    i = round(total_in - f * 12, decimals)
    if i >= 12:  # guards float-rounding edge cases the pre-rounded total_in above doesn't catch
        f += 1
        i = round(i - 12, decimals)
    i_str = str(int(round(i))) if decimals == 0 else f'{i:.{decimals}f}'
    return f'{f} FT {i_str} IN'

# ---------------------------------------------------------------------------
# Rate-of-change + named-storm rate signatures - shared by build_trend_charts.py (the Harney/
# Monroe/Jesup rate-of-change charts) and build_jeffrey_predictor.py (the flood gate + the
# historical-analog candidate pool), so "what counts as flooding" can never drift between them.
#
# A local copy of the 7 hand-curated entries from build_fan_chart_data.STORM_PEAKS (label+value
# only, not imported - same small-independent-copy convention this project already uses for
# to_eastern/_compact_time/etc. across several files, and avoids a real import-cycle risk since
# build_fan_chart_data.py does real work at import time).
# ---------------------------------------------------------------------------
NAMED_STORM_PEAKS = ds.NAMED_STORM_PEAKS  # single authoritative copy now in data_store.py

STORM_RATE_LOOKBACK_DAYS = 14  # how far back from each storm's own crest date to look for its
                                # fastest sustained rise - deliberately short: per explicit user
                                # instruction this is about the INITIAL rise to crest only, the
                                # long fade back to normal afterward is not a concern.

RATE_SMOOTH_MINUTES = 300  # 5 hours - the shared target smoothing duration passed as
                            # rate_of_change()'s target_minutes everywhere on the LIVE side (this
                            # module's is_flooding_now, build_trend_charts.py's rate charts,
                            # build_jeffrey_predictor.py's current-rate feature), so the gate and
                            # every chart agree on what "the current rate of rise" means. Picked
                            # empirically against Harney's real 15-min cache: enough to bring
                            # sensor-quantization noise's std down from ~0.145 ft/day (a bare
                            # 5-point window) to ~0.08 ft/day, well clear of diminishing returns
                            # past this, while staying far more responsive than a 12-24h window.

def smooth_series(values, window=5):
    """Centered moving average, truncated at the edges (averages whatever's actually inside the
    window there rather than padding/extrapolating). This is the literal "average at least three
    datapoints to smooth out normal sensor noise" the user asked for - window=5 comfortably
    satisfies "at least three" while still responding quickly to a real new trend."""
    n = len(values)
    half = window // 2
    out = []
    for i in range(n):
        lo, hi = max(0, i - half), min(n, i + half + 1)
        out.append(sum(values[lo:hi]) / (hi - lo))
    return out

def smooth_series_live_tapered(values, window=5):
    """Same centered moving average as smooth_series, but for the live (most-recent) edge
    specifically, where "truncated at the edge" otherwise quietly turns into something much
    worse than it sounds: with no future points available, the window can't shrink by losing
    future entries the way it does at the start of the series - at the very last point it still
    reaches a full `half` points BACKWARD, so a wide window (RATE_SMOOTH_MINUTES_BY_LAKE's 2-4
    days) makes the newest, most decision-relevant output point a ~1-2 day BACKWARD average, not
    a quick reaction to what the lake is actually doing right now. That's exactly the "you can
    see the lake change direction nearly a full day before the rate of change graph shows it"
    lag a user reported (2026-12-16) looking at the live charts - the interior of the series was
    never the problem (there it's genuinely centered, roughly unbiased), only the live tail is.

    Fix: shrink the EFFECTIVE half-width toward the live edge too (not just the forward reach,
    which is already capped by running out of future points) - down to a 2-point floor right at
    the last point (a 3-point window: the same "at least three" noise floor smooth_series' own
    original window=5 default was built around), growing back up to the full tuned `half` once
    there are `half` points of real room between a point and "now". Everything more than `half`
    points from the live edge is unchanged from smooth_series - this only reshapes the last
    stretch, where the original code's "truncated at the edges" comment turned out not to mean
    what it sounds like it means."""
    # 2026-12-19 correction: the original 2-point floor above was far too aggressive for the dense
    # 15-min Harney/Monroe series - a 3-raw-point (~45 min) window at the tail is pure sensor
    # quantization noise (+/-0.01 ft steps = +/-1 ft/day apparent rate), which made the live edge of
    # every rate chart plunge/spike and blew out the y-axis (user-reported "unusable"). The floor is
    # now a THIRD of the tuned half-width (at least 2 points): still reacts much sooner than the
    # full 1-2 day backward average, without dropping below a window wide enough to be stable.
    n = len(values)
    half = window // 2
    tail_floor = max(2, half // 3)
    out = []
    for i in range(n):
        dist_from_end = n - 1 - i
        effective_half = min(half, max(tail_floor, dist_from_end))
        lo, hi = max(0, i - effective_half), min(n, i + effective_half + 1)
        out.append(sum(values[lo:hi]) / (hi - lo))
    return out

def _time_windowed_rates(mids, dvs, dts, target_minutes):
    """Rate = (net rise)/(elapsed time) over a TIME window of ~target_minutes centred on each point
    (sum of dv / sum of dt of every step whose midpoint falls inside) - NOT an average over a fixed
    number of readings. A point-count window silently covers very different durations when cadence
    changes: Jesup's series is hourly real readings followed by 15-min Harney/Monroe-estimated
    points at the live tail, so a count-sized window shrinks to a few hours there and the +/-0.01 ft
    quantization of the estimates showed up as a spurious positive rate while the lake was falling
    (user-reported 2026-12-30). Weighting each step by its duration also stops dense 15-min steps from
    out-voting sparse ones. At the live edge (no future data) the half-width tapers to a third of the
    full half-width - the same idea as smooth_series_live_tapered, but in hours, not points."""
    import bisect
    half = datetime.timedelta(minutes=target_minutes / 2.0)
    floor = half / 3
    n = len(mids)
    cdv = [0.0]; cdt = [0.0]
    for dv, dt in zip(dvs, dts):
        cdv.append(cdv[-1] + dv); cdt.append(cdt[-1] + dt)
    end = mids[-1]
    out = []
    for i, m in enumerate(mids):
        h = min(half, max(floor, end - m))
        lo = bisect.bisect_left(mids, m - h)
        hi = bisect.bisect_right(mids, m + h)
        dt = cdt[hi] - cdt[lo]
        out.append((m, (cdv[hi] - cdv[lo]) / dt if dt > 0 else 0.0))
    return out

def rate_of_change(dated_values, window=5, target_minutes=None):
    """dated_values: sorted [(datetime, value_ft), ...] at NATIVE fetched resolution - never
    resampled/bucketed into a coarser cadence before this call. Computes the raw ft/day slope
    between each consecutive pair (placed at that pair's midpoint time), then smooths that raw-
    slope series via smooth_series - a rolling average over consecutive RAW readings, not an
    average over a fixed time window/bucket. This distinction matters: these charts are used to
    make real flooding decisions, so losing hours of already-available fresh readings to a coarser
    bucket (an earlier draft of this did exactly that, and was corrected) would be a real
    regression, not a cosmetic one - every output point still sits at its own native timestamp,
    and the most recent output always reflects the single latest reading.

    `target_minutes`, when given, overrides `window` by converting a target smoothing DURATION into
    a point-count sized to THIS series' own native spacing (its median consecutive-point gap) -
    found necessary after Harney/Monroe's native 15-min USGS readings turned out to jitter +/-0.01
    ft step to step (confirmed directly against the live cache), which at a 15-min step alone is a
    spurious +/-~1 ft/day apparent rate - sensor quantization noise, not a real rate of rise. A
    fixed small point-count window (e.g. 5) barely dents that at a dense 15-min cadence, while the
    same point count is already plenty at Jesup's sparser native ~60-min cadence. Sizing the window
    from a shared target DURATION instead of a shared point COUNT lets every lake's rate chart
    reflect roughly the same real-world smoothing window regardless of how often its own source
    happens to report - still zero bucketing, still one output point per native input pair, only
    the rolling window's point-count adapts."""
    if len(dated_values) < 2:
        return []
    raw_rates, mids, dvs, dts = [], [], [], []
    for (t0, v0), (t1, v1) in zip(dated_values, dated_values[1:]):
        dt_days = (t1 - t0).total_seconds() / 86400.0
        if dt_days <= 0:
            continue
        raw_rates.append((v1 - v0) / dt_days)
        mids.append(t0 + (t1 - t0) / 2)
        dvs.append(v1 - v0)
        dts.append(dt_days)
    if target_minutes is not None and len(mids) >= 3:
        return _time_windowed_rates(mids, dvs, dts, target_minutes)
    if target_minutes is not None and len(dated_values) >= 3:
        gaps_min = sorted((b[0] - a[0]).total_seconds() / 60 for a, b in zip(dated_values, dated_values[1:]))
        median_gap = gaps_min[len(gaps_min) // 2] or 1.0
        window = max(3, int(round(target_minutes / median_gap)))
        if window % 2 == 0:
            window += 1
    return list(zip(mids, smooth_series_live_tapered(raw_rates, window)))

def _storm_year(label):
    import re
    return int(re.search(r'(19|20)\d{2}', label).group(0))

_storm_rate_markers_cache = None
_storm_crest_dates_cache = None

def storm_rate_markers():
    """One {'label', 'value': ft_per_day} per NAMED_STORM_PEAKS entry - the fastest smoothed rate
    of rise reached in the STORM_RATE_LOOKBACK_DAYS before that storm's own crest date (found by
    searching that label's year for the day whose level lands closest to the recorded peak value).
    Computed once per process (module-level cache) - jesup_harney_merged.csv doesn't change within
    a run. Deliberately the SAME shape as STORM_PEAKS/PERSONAL_THRESHOLDS so it can reuse
    in_range_markers-style rendering. Daily resolution only - the sole resolution locally available
    back to Frances/Jeanne 2004 and Fay 2008; a one-time historical computation, not something
    applied to live data (see rate_of_change's own docstring for why the live side stays at native
    resolution instead)."""
    global _storm_rate_markers_cache, _storm_crest_dates_cache
    if _storm_rate_markers_cache is not None:
        return _storm_rate_markers_cache
    daily = ds.jesup_harney_daily()
    out, crest_dates = [], {}
    for sp in NAMED_STORM_PEAKS:
        year = _storm_year(sp['label'])
        candidates = [(d, v) for d, v in daily.items() if d.year == year]
        if not candidates:
            continue
        crest_date = min(candidates, key=lambda dv: abs(dv[1] - sp['value']))[0]
        crest_dates[sp['label']] = crest_date
        window_start = crest_date - datetime.timedelta(days=STORM_RATE_LOOKBACK_DAYS)
        window_days = sorted(d for d in daily if window_start <= d <= crest_date)
        dated = [(datetime.datetime.combine(d, datetime.time()), daily[d]) for d in window_days]
        rates = rate_of_change(dated, window=5)
        if not rates:
            continue
        out.append({'label': sp['label'], 'value': round(max(r for _, r in rates), 3)})
    _storm_rate_markers_cache = out
    _storm_crest_dates_cache = crest_dates
    return out

def storm_crest_dates():
    """{label: crest_date} - the same cache storm_rate_markers()/storm_label_for_day() populate,
    exposed publicly for build_jeffrey_predictor.py's curve-matching (needs each named storm's own
    crest date to build its onset-to-post-crest comparison window)."""
    storm_rate_markers()  # ensure the cache is populated
    return dict(_storm_crest_dates_cache or {})

def storm_label_for_day(day):
    """The named storm whose own STORM_RATE_LOOKBACK_DAYS rise-window contains `day` - the exact
    window build_jeffrey_predictor.py's candidate-eligibility check draws matches from, so in
    practice any eligible analog day falls inside exactly one of these. Returns None if `day`
    doesn't land in any (shouldn't normally happen for an eligible candidate, but the match should
    degrade to a plain date rather than crash if it ever does). Used so the predictor chart's
    legend can read "TS Fay 2008" instead of a bare, less meaningful date."""
    storm_rate_markers()  # ensure the cache (and crest dates) are populated
    for label, crest in (_storm_crest_dates_cache or {}).items():
        if crest - datetime.timedelta(days=STORM_RATE_LOOKBACK_DAYS) <= day <= crest:
            return label
    return None

# ---------------------------------------------------------------------------
# Plain signed-feet tick labeling - for the Historical Storm Match Model chart's y-axis, which
# plots height RELATIVE TO today's real level (0 ft = now) rather than absolute feet+inches: the
# historical analog line is height-shifted by construction, so its own absolute labels would be
# misleading (a reader could easily mistake a shifted analog's displayed height for what that
# historical event actually, really reached) - a plain "+1 FT"/"-1 FT" relative scale has no such
# ambiguity, per explicit user request.
# ---------------------------------------------------------------------------
NICE_SIGNED_FT_STEPS = [0.25, 0.5, 1, 2, 5, 10, 20]

def nice_signed_ticks(y_min, y_max, target_count=4):
    span = y_max - y_min
    raw_step = span / target_count if span > 0 else NICE_SIGNED_FT_STEPS[0]
    step = next((s for s in NICE_SIGNED_FT_STEPS if s >= raw_step),
                NICE_SIGNED_FT_STEPS[-1] * math.ceil(raw_step / NICE_SIGNED_FT_STEPS[-1]))
    first = math.ceil(y_min / step - 1e-9) * step
    ticks, v = [], first
    while v <= y_max + 1e-9:
        ticks.append(round(v, 6))
        v += step
    return ticks or [round((y_min + y_max) / 2, 6)]

def signed_ft_label(v):
    if abs(v) < 1e-9:
        return '0 FT'
    sign = '+' if v > 0 else '-'
    return f'{sign}{abs(v):g} FT'

def is_flooding_now(recent_series):
    """recent_series: Jesup's real (datetime, height_ft) readings at native SJRWMD telemetry
    resolution (no downsampling), covering at least the last ~33 days. True if the smoothed rate
    of rise has, at some point in the last 30 days (measured back from this series' own latest
    point, not wall-clock "now" - avoids any timezone-awareness mismatch), reached at least the
    WEAKEST of the named storms' own initial-rise signatures - i.e. one of storm_rate_markers()'s
    lines would be "visible" against the live rate. Comparing a full-resolution live rate against a
    daily-resolution historical marker is an intentional, documented asymmetry (full resolution is
    strictly more responsive, never less, than the daily signature it's compared against), not a
    degradation of the live side to match."""
    markers = storm_rate_markers()
    if not markers:
        return False
    series = sorted(recent_series)
    rates = rate_of_change(series, target_minutes=RATE_SMOOTH_MINUTES)
    if not rates:
        return False
    cutoff = series[-1][0] - datetime.timedelta(days=30)
    recent_rates = [r for t, r in rates if t >= cutoff]
    if not recent_rates:
        return False
    return max(recent_rates) >= min(m['value'] for m in markers)
