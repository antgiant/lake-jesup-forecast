"""The "Historical Storm Match Model" - a Jesup-only chart for the scheduled email, built per the
user's explicit spec: during a flood, find the closest historical analog, height-shift that
analog's whole trajectory so it lines up with today's real level, and project the next 7 days as
that shifted analog adjusted for the DIFFERENCE between the rain that actually fell historically
and the rain forecast now - with small arrows showing where and how much that rain difference is
pulling the projection away from (or back toward) the historical line.

MATCHING METHOD (rewritten per explicit user request, replacing an earlier single-point z-scored
feature vector - height/trailing-week-rate/trailing-rain/bend - with direct curve comparison):
candidates are the 7 NAMED_STORM_PEAKS ("all the storms on record"), each represented as its own
onset-to-past-crest CURVE - not a single day's snapshot. Matching a rigid parametric equation
(Richards/Gamma unit hydrograph) to this basin's curves first was considered and rejected: Jesup's
level is governed as much by St. Johns River backwater (Harney/Monroe) as by local rain, which
produces messy, asymmetric, basin-specific shapes a generic equation would distort before the
comparison even started - and this project doesn't need a fitted equation to extrapolate anyway
(the projection below borrows the matched analog's own REAL continuation, not a synthetic curve).
Instead:
  1. Each curve is onset-aligned (t=0 at the day the rise leading up to its own crest/"now" first
     became clearly elevated - find_onset(), using its own ONSET_RATE_FLOOR, not storm_rate_
     markers()'s eligibility floor - see find_onset's docstring for why those can't be the same
     number) and baseline-subtracted (delta_y = height - height at onset), not plotted in absolute
     elevation - so two storms that produced the same net rise from different starting lake levels
     still compare as alike.
  2. Compared via Dynamic Time Warping (dtw_align()) over (delta_y, rate-of-rise, Harney-minus-
     Monroe) triples - DTW allows one storm's rise to run faster/slower than another's and still
     align correctly, which a point-for-point distance can't do once their timings diverge even
     slightly.
  3. Combined with a separate antecedent-stage term (the ABSOLUTE difference in each storm's own
     starting lake level) - per explicit user instruction, since Jesup's floodplain storage
     geometry changes once the water spreads out of the main channel, so two rises of similar SHAPE
     starting from very different base levels aren't equally good analogs.
The live event's own curve runs onset-to-now ("as many days as needed to capture the full curve" -
however long that currently is), not a fixed window; historical curves run onset-to-(crest +
STORM_POST_CREST_DAYS) - enough to show the turn-over at the crest, not the long multi-week fade
back to normal this project has already said isn't a concern (see storm_label_for_day's own note).

Flood gate (whether to show this chart at all) is unchanged: chart_markers.is_flooding_now() - rate
of rise matching a named storm's own initial-rise signature, not a height percentile.

Usage: python build_jeffrey_predictor.py (no args; reads data_store's cached Jesup/Harney/Monroe
series, jesup_harney_merged.csv, monroe_dv.rdb, and predict_jesup_crest's upper-basin/local ASOS
rain accessors (cached per-station under cache/once/); writes jeffrey_predictor.png - or deletes it
if the flood signature isn't currently present)
"""
import datetime, json, math, os
import build_email_charts as bec
import predict_jesup_crest as p
import chart_markers as cm
import data_store as ds

# This step's output lives in the sibling dashboard/ checkout, not this forecast/ repo - anchored
# to this script's own location.
DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dashboard')
JEFFREY_PNG = os.path.join(DASHBOARD_DIR, 'jeffrey_predictor.png')
JEFFREY_PNG_DARK = os.path.join(DASHBOARD_DIR, 'jeffrey_predictor_dark.png')

def _remove_stale_jeffrey_png():
    for path in (JEFFREY_PNG, JEFFREY_PNG_DARK):
        if os.path.exists(path):
            os.remove(path)

ONSET_LOOKBACK_DAYS = 30    # how far back to search for a rise's own onset - same convention as
                            # chart_markers.is_flooding_now()'s own 30-day lookback, reused rather
                            # than inventing a second number.
ONSET_RATE_FLOOR = 0.05     # ft/day - a plain "genuinely rising, not just noise" bar for onset
                            # detection specifically. Deliberately NOT storm_rate_markers()'s own
                            # eligibility floor (min of the 7 storms' own peak rates): one of
                            # those, Nicole 2022, is slightly NEGATIVE, which makes that floor
                            # useless here - walking backward from a day near a rate floor that
                            # low almost never finds a "below floor" day, so onset detection would
                            # just hit the lookback cap every time instead of finding where the
                            # rise actually began.
STORM_POST_CREST_DAYS = 10  # how far past each historical storm's own crest its comparison curve
                            # extends - long enough to show the bend-over/initial decline that's
                            # the whole point of comparing full curves instead of a single
                            # snapshot, short of the long multi-week recession this project has
                            # already said isn't a concern (see storm_label_for_day's docstring).
CREST_SANITY_TOLERANCE_FT = 1.0  # how far a storm's recorded crest height is allowed to sit below
                                  # its own onset-to-crest+10 window's actual peak before that
                                  # candidate is excluded - comfortably above the largest gap seen
                                  # among the 6 genuinely-fine storms (0.42 ft, Frances 2004 - likely
                                  # ordinary daily-mean smoothing), comfortably below Nicole 2022's
                                  # 2.11 ft gap (a real data problem - see the exclusion check below).

Y0_WEIGHT = 0.25  # how much the antecedent-stage (starting lake level) term counts relative to
                  # the curve-shape (DTW) term in find_storm_analog()'s combined score - NOT equal
                  # weight. Confirmed live: on the Nov 2026 event, TS Fay 2008 tracked the live
                  # curve's SHAPE almost exactly end to end, visually confirmed by the user, but
                  # lost to Ian 2022 under equal weighting purely because Fay's 2008 onset started
                  # from a drought-era ~0.9 ft base vs today's ~5.3 ft - a real difference, but not
                  # one that should override an otherwise clearly-better shape match. A hard
                  # antecedent-stage filter (e.g. "only consider storms within 1 ft of today's
                  # level") was tried and rejected - it excludes ALL 7 named storms for this live
                  # event, none of which started within 1 ft of today's elevated base. 0.25 keeps
                  # antecedent-stage as a tiebreaker between near-equal shape matches without
                  # letting it override a clearly better-shaped candidate - picked per explicit
                  # user choice after being shown both renderings side by side.

def load_historical():
    """{date: height_ft}, {date: rain_in}, {date: harney_ft NAVD88}, {date: monroe_ft NAVD88}.
    `rain` is predict_jesup_crest.fetch_relevant_rain_daily() - upper-basin + local (Sanford)
    summed, the two rainfall locations the Wooley model's own regression found predictive - not
    data_store's single Open-Meteo point near Jesup's own coordinates, which isn't one of those
    two locations at all. Covers 1996-present in one call (cached incrementally), so the SAME
    dict also serves as the "live/recent" rain source below - there's no separate historical-vs-
    recent split needed."""
    return ds.jesup_harney_daily(), p.fetch_relevant_rain_daily(), ds.harney_daily(), ds.monroe_daily()

def historical_daily_rates(heights):
    dated = [(datetime.datetime.combine(d, datetime.time(), tzinfo=datetime.timezone.utc), v)
              for d, v in sorted(heights.items())]
    return {t.date(): r for t, r in cm.rate_of_change(dated, window=5)}

def daily_mean(series):
    """(datetime, value) tuples -> {date: mean value}, bucketed by calendar date - the live side's
    equivalent of the historical daily-mean series (predict_jesup_crest.py's regression, and every
    *_daily() accessor in data_store.py, are all fit on/built from daily MEANS, not instantaneous
    readings), so the live curve compares apples-to-apples against historical curves. Today's own
    bucket is necessarily a PARTIAL mean (the day isn't over yet) - accepted as the best available
    estimate of where today's curve point sits, same spirit as this project's other "use the
    freshest available reading" choices."""
    buckets = {}
    for t, v in series:
        buckets.setdefault(t.astimezone(datetime.timezone.utc).date(), []).append(v)
    return {d: sum(vs) / len(vs) for d, vs in buckets.items()}

def find_onset(rates, end_day, floor=ONSET_RATE_FLOOR, lookback_days=ONSET_LOOKBACK_DAYS):
    """Finds where the rise leading up to end_day (a crest, or "now") actually began. NOT a simple
    "walk back from end_day while above floor": end_day itself typically has a rate near ZERO -
    that's what makes a crest a crest (and "now", sitting at/just past its own crest, is no
    different) - so a naive backward walk starting there would immediately terminate. Instead:
    find the single fastest-rate day within the lookback window first (the steepest part of the
    rise), then walk backward FROM THAT day until the rate first drops below floor - the day after
    that is the onset. Also correctly skips over an EARLIER, separate minor bump within the lookback
    window (a brief lull back below floor in between means the climb back above it starts a new,
    later stretch, not a continuation of the old one)."""
    earliest = end_day - datetime.timedelta(days=lookback_days)
    window = [(d, rates[d]) for d in rates if earliest <= d <= end_day]
    if not window:
        return end_day
    d = max(window, key=lambda dv: dv[1])[0]
    while d > earliest:
        prev = d - datetime.timedelta(days=1)
        if rates.get(prev, float('-inf')) < floor:
            return d
        d = prev
    return earliest

ONSET_STATE_PATH = os.path.join(ds.FORECAST_DIR, 'jeffrey_onset_state.json')
ONSET_STATE_MAX_GAP_DAYS = 3  # if this script hasn't run (gate inactive) for longer than this,
                              # treat the next active cycle as a genuinely NEW event, not a
                              # continuation - same spirit as build_correction_charts.py's own
                              # MAX_GAP convention for "has this been dormant long enough to reseed."

def get_stable_onset(live_rates, live_end):
    """find_onset() re-run fresh every cycle was a real bug, user-caught: it finds the single
    FASTEST-rate day within a SLIDING 30-day lookback ending at "today", then walks backward from
    THERE - so as a long-running event (weeks, not days) produces a later secondary rain pulse with
    a higher instantaneous rate than its own original onset, the detected onset silently jumps
    FORWARD to anchor on that later spike instead of the event's true start (confirmed directly:
    onset moved from 2026-11-16 to 2026-11-18 between two runs less than a day apart, with no new
    storm - likely compounded by Nov 18's rate sitting only marginally above ONSET_RATE_FLOOR,
    making it sensitive to ordinary data-revision noise too). Each jump re-bases the whole live
    curve's t=0, which is what visually reads as "the historical overlay keeps getting pulled to
    the right" - the live curve's own reference point is moving, not the historical one.

    Fixed by making the onset STICKY for the duration of one continuous event: computed fresh via
    find_onset() only the first time (or after a long-enough gap implies the previous event truly
    ended - see ONSET_STATE_MAX_GAP_DAYS), then persisted and reused unchanged every subsequent
    cycle regardless of what new rate spikes occur later in the same event."""
    today = live_end
    state = None
    try:
        state = json.load(open(ONSET_STATE_PATH))
    except FileNotFoundError:
        pass
    if state is not None:
        last_seen = datetime.date.fromisoformat(state['last_seen'])
        if (today - last_seen).days <= ONSET_STATE_MAX_GAP_DAYS:
            onset = datetime.date.fromisoformat(state['onset'])
            # Merge, not replace - get_stable_peak() below persists its own 'peak_date' field into
            # this same file once a crest is confirmed, and a continuing event's onset update must
            # not silently wipe that back out every cycle.
            state['last_seen'] = today.isoformat()
            json.dump(state, open(ONSET_STATE_PATH, 'w'))
            return onset
    # No state, or the gap implies the previous event truly ended - a genuinely NEW event, so any
    # 'peak_date' left over from that prior event must NOT carry forward (it would wrongly mark
    # this brand-new rise as already past some unrelated old crest) - write a fresh dict, not a
    # merge, deliberately dropping it.
    onset = find_onset(live_rates, live_end)
    json.dump({'onset': onset.isoformat(), 'last_seen': today.isoformat()}, open(ONSET_STATE_PATH, 'w'))
    return onset

PEAK_CONFIRM_DAYS = 2  # the live curve's own smoothed max must sit at least this many days before
                       # its LAST point before being treated as a genuine, settled crest rather than
                       # today's tentative high-water mark (which could still be the tip of an
                       # ongoing rise) - same "confirm before committing" spirit as
                       # ONSET_STATE_MAX_GAP_DAYS above.

def get_stable_peak(live_dates, live_heights):
    """Returns (peak_date, already_peaked). STICKY once established, same stability spirit (and
    same underlying reason) as get_stable_onset(): a smoothed-max search re-run fresh every cycle
    would be exposed to the exact class of bug get_stable_onset() was built to fix - as new
    readings arrive near the tip of the curve, which day looks like "the" smoothed peak can jitter
    cycle to cycle, which would silently move the peak-to-peak alignment this feeds (see its call
    site) every time it jitters. Persisted into the same ONSET_STATE_PATH file (one state blob per
    event) rather than a separate file, since both are scoped to "this one continuous event" and
    get_stable_onset()'s own merge/reset logic already handles starting fresh for a new event."""
    try:
        state = json.load(open(ONSET_STATE_PATH))
    except FileNotFoundError:
        state = None
    if state and state.get('peak_date'):
        return datetime.date.fromisoformat(state['peak_date']), True

    smoothed = cm.smooth_series([live_heights[d] for d in live_dates], window=5)
    peak_idx = max(range(len(live_dates)), key=lambda i: smoothed[i])
    peak_date = live_dates[peak_idx]
    confirmed = (len(live_dates) - 1 - peak_idx) >= PEAK_CONFIRM_DAYS
    if confirmed and state is not None:
        state['peak_date'] = peak_date.isoformat()
        json.dump(state, open(ONSET_STATE_PATH, 'w'))
    return peak_date, confirmed

def build_sequence(heights, harney, monroe, rates, onset, end):
    """Returns (dates, raw_triples, y0) for day in [onset, end] (inclusive) where height, rate,
    Harney, and Monroe are ALL available that day - dates and raw_triples are parallel lists (same
    index = same day). raw_triples: (delta_y, rate, harney_minus_monroe) - NOT yet normalized
    (find_storm_analog pools every candidate's triples together first so one shared scale applies
    to all of them, live curve included). y0 = height at onset (the pre-storm baseline the whole
    curve is measured relative to)."""
    y0 = heights.get(onset)
    if y0 is None:
        return [], [], None
    dates, triples = [], []
    d = onset
    while d <= end:
        if d in heights and d in rates and d in harney and d in monroe:
            dates.append(d)
            triples.append((heights[d] - y0, rates[d], harney[d] - monroe[d]))
        d += datetime.timedelta(days=1)
    return dates, triples, y0

def dtw_align(seq_a, seq_b):
    """OPEN-END Dynamic Time Warping with alignment-path recovery over two sequences of equal-
    dimension feature tuples (here: normalized (delta_y, rate, harney_minus_monroe) triples) -
    `seq_a` is the live/query curve, `seq_b` the (usually longer) historical candidate. The minimum
    cumulative Euclidean-step-cost alignment, allowing either sequence to locally stretch/compress
    so two storms with the same shape but different speeds still match well. Hand-rolled (no
    scipy/dtaidistance - this project stays dependency-free throughout, see AGENTS.md's "No numpy/
    sklearn/pandas" convention).

    FIXED start, OPEN end - NOT classic/global DTW, which forces BOTH sequences' endpoints to
    align. Fixing the start matches the onset-alignment design (both curves genuinely begin at
    their own onset, a meaningful t=0). But forcing the END to align too was a real bug, caught by
    the user visually: it meant seq_a's last point (today) was ALWAYS reported as matching seq_b's
    own LAST point - whatever day that happened to be (here, every candidate's own crest+
    STORM_POST_CREST_DAYS) - by construction, regardless of whether the shapes actually matched
    there. For Ian 2022 specifically, that forced "today" onto a day deep in Ian's OWN post-crest
    decline, so the displayed analog showed a nearly-flat-then-declining shape while the live curve
    was still rising - a visibly wrong chart despite a mathematically well-defined distance. The fix
    is the standard "open-end"/subsequence DTW relaxation: let the alignment path end at WHICHEVER
    seq_b index actually minimizes cost, not force it all the way to seq_b's own last point.

    Returns (total_cost, path) where path is [(i, j), ...] from (0, 0) to (len(seq_a)-1, best_j) in
    order - best_j is whatever point in seq_b the open end actually landed on, which is exactly
    what the caller needs (the "today corresponds to here" anchor)."""
    n, m = len(seq_a), len(seq_b)
    INF = float('inf')
    cost = [[INF] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            step_cost = math.dist(seq_a[i - 1], seq_b[j - 1])
            best_prev_cost, best_prev = min(
                (cost[i - 1][j], (i - 1, j)), (cost[i][j - 1], (i, j - 1)), (cost[i - 1][j - 1], (i - 1, j - 1)),
                key=lambda o: o[0])
            cost[i][j] = step_cost + best_prev_cost
            back[i][j] = best_prev
    best_j = min(range(1, m + 1), key=lambda j: cost[n][j])
    path, i, j = [], n, best_j
    while (i, j) != (0, 0):
        path.append((i - 1, j - 1))
        i, j = back[i][j]
    path.reverse()
    return cost[n][best_j], path

def warped_day_map(path, cand_dates):
    """{live_index: historical_date} - for every index in the live curve, the historical calendar
    date the DTW alignment path actually matched it to. When the path locally stretches (one live
    point mapped to several historical ones) or compresses (several live points mapped to one
    historical point), each live index keeps the LAST (most-advanced) historical date it was paired
    with, since `path` visits pairs in increasing order - representative of where that stretch
    ultimately settles. This is what makes the displayed "historical analog" line a true WARPED
    overlay instead of a naive fixed calendar offset - see dtw_align()'s and find_storm_analog()'s
    docstrings for the visual bug a naive calendar slice produced."""
    out = {}
    for i, j in path:
        out[i] = cand_dates[j]
    return out

def find_storm_analog(live_dates, live_triples, live_y0, candidates):
    """live_*: this event's own onset-to-now curve (build_sequence's output). candidates: list of
    (label, dates, triples, y0) for each eligible named storm. Returns (label, day_map, dtw_dist,
    y0_diff, combined_score) for the best match, or (None, None, None, None, None) if no candidate
    has a usable curve. `day_map`: warped_day_map(path, dates) for the winning candidate - the
    caller needs this (not just a single "today" anchor) to draw the historical overlay WARPED to
    match the live curve point-for-point, not as a naive fixed calendar offset (see
    warped_day_map's docstring for why that distinction matters).

    Every triple (live and historical) is normalized together - z-scored per-dimension across the
    POOL of points actually being compared (this match set only, not the whole 30-year record: DTW
    step-costs need to be comparable in scale across THESE specific curves) - before DTW runs."""
    candidates = [(label, dates, triples, y0) for label, dates, triples, y0 in candidates if triples]
    if not candidates:
        return None, None, None, None, None, None

    all_points = list(live_triples) + [t for _, _, triples, _ in candidates for t in triples]
    n_dims = len(all_points[0])
    means = [sum(p[k] for p in all_points) / len(all_points) for k in range(n_dims)]
    stds = [max(1e-6, (sum((p[k] - means[k]) ** 2 for p in all_points) / len(all_points)) ** 0.5) for k in range(n_dims)]

    def normalize(triples):
        return [tuple((t[k] - means[k]) / stds[k] for k in range(n_dims)) for t in triples]

    live_norm = normalize(live_triples)
    scored = []
    for label, dates, triples, y0 in candidates:
        dist, path = dtw_align(live_norm, normalize(triples))
        scored.append({'label': label, 'dates': dates, 'path': path, 'dtw_dist': dist,
                        'y0_diff': abs(live_y0 - y0)})

    # Both components z-scored across the 7 candidates (NOT against the whole 30-year record -
    # same reasoning as the triples above: what matters is how THESE candidates rank against each
    # other) so the curve-shape term (dtw_dist) and the antecedent-stage term (y0_diff) end up on
    # comparable scales before being combined - otherwise whichever happened to have the larger raw
    # units would silently dominate the match regardless of which one is actually more informative.
    def zscore_key(key):
        vals = [s[key] for s in scored]
        mean = sum(vals) / len(vals)
        std = max(1e-6, (sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5)
        return mean, std

    dtw_mean, dtw_std = zscore_key('dtw_dist')
    y0_mean, y0_std = zscore_key('y0_diff')
    for s in scored:
        s['combined'] = (s['dtw_dist'] - dtw_mean) / dtw_std + Y0_WEIGHT * (s['y0_diff'] - y0_mean) / y0_std

    best = min(scored, key=lambda s: s['combined'])
    day_map = warped_day_map(best['path'], best['dates'])
    return best['label'], day_map, best['dtw_dist'], best['y0_diff'], best['combined']

def fit_rain_to_level(heights, rain):
    """Hand-rolled single-variable OLS slope (height(t+1)-height(t) ~ a + b*rain(t)), same
    by-hand-regression spirit as the rest of this project. Only the slope is needed - the
    projection only ever applies a DIFFERENCE in rain between two days, so the intercept cancels."""
    xs, ys = [], []
    for d in sorted(heights):
        d1 = d + datetime.timedelta(days=1)
        if d1 not in heights or d not in rain:
            continue
        xs.append(rain[d]); ys.append(heights[d1] - heights[d])
    n = len(xs)
    sx, sy, sxx, sxy = sum(xs), sum(ys), sum(x * x for x in xs), sum(x * y for x, y in zip(xs, ys))
    denom = n * sxx - sx * sx
    return (n * sxy - sx * sy) / denom if abs(denom) > 1e-9 else 0.0

def _compact_time(dt):
    """'2 pm' / '2:15 pm' - same compact convention used throughout this project
    (email_social_card.py, build_correction_charts.py)."""
    h = dt.hour
    ampm = 'pm' if h >= 12 else 'am'
    h = h % 12
    if h == 0:
        h = 12
    return f'{h} {ampm}' if dt.minute == 0 else f'{h}:{dt.minute:02d} {ampm}'

def fmt_dt_label(dt):
    return f"{dt.strftime('%a')} {dt.month}/{dt.day} @ {_compact_time(dt)}"

def to_observed_points(series, now_utc, days_back=7):
    cutoff = now_utc - datetime.timedelta(days=days_back)
    out = []
    for t, v in series:
        t_utc = t.astimezone(datetime.timezone.utc)
        if t_utc < cutoff:
            continue
        out.append({'days_ahead': (t_utc - now_utc).total_seconds() / 86400.0, 'median': v})
    return out

def to_observed_points_flagged(triples, now_utc, days_back=7):
    """Same as to_observed_points, but for (datetime, value, is_estimated) triples - keeps each
    point's own 'estimated' flag so build_email_charts.draw_chart can color a SINGLE continuous
    line per-segment (its 'estimated_color' series key) instead of needing two separate series
    pre-split via data_store.split_estimated() - that approach broke as soon as a single gauge-
    offline stretch could produce more than one separate estimated run (see data_store.py)."""
    cutoff = now_utc - datetime.timedelta(days=days_back)
    out = []
    for t, v, est in triples:
        t_utc = t.astimezone(datetime.timezone.utc)
        if t_utc < cutoff:
            continue
        out.append({'days_ahead': (t_utc - now_utc).total_seconds() / 86400.0, 'median': v, 'estimated': est})
    return out

def main():
    # Jesup's own gauge can go offline for hours at a time (confirmed live) - jesup_with_fallback
    # fills any such gap with the Harney+Monroe translation formula (bias-corrected against the
    # last real reading), same as build_trend_charts.py's height/rate charts. now_series (used for
    # every NUMERIC purpose below - the flood gate, current height/rate, the analog search) is the
    # full combined real+estimated series; real_obs/estimated_obs (split out further down, only for
    # the chart's own "Observed" line) keep the estimated portion visually distinct.
    jesup_triples = ds.jesup_with_fallback()
    now_series = [(t, v) for t, v, _ in jesup_triples]
    if not cm.is_flooding_now(now_series):
        print("Jesup's rate of rise hasn't matched any named storm's initial-rise signature in "
              "the last 30 days - skipping the Historical Storm Match Model this cycle.")
        _remove_stale_jeffrey_png()
        print('  removed stale jeffrey_predictor.png')
        return

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    anchor_eastern = bec.to_eastern(now_utc)
    today = now_utc.date()
    current_height = now_series[-1][1]

    # Upper-basin + local QPF forecast, summed - same two locations as rain_hist below (see
    # predict_jesup_crest.fetch_relevant_rain_forecast()'s docstring), just the FUTURE-only half:
    # rain not yet fallen. rain_hist (loaded next) already covers every day through today, real
    # data - no separate "recent" fetch is needed for past/live days.
    rain_forecast = p.fetch_relevant_rain_forecast()

    heights, rain_hist, harney_d, monroe_d = load_historical()
    rates_hist = historical_daily_rates(heights)

    # --- Build this event's own onset-to-now curve -------------------------------------------
    live_heights = daily_mean(now_series)
    live_harney = daily_mean(ds.harney_series(navd88=True))
    live_monroe = daily_mean(ds.monroe_series(navd88=True))
    live_dated = [(datetime.datetime.combine(d, datetime.time(), tzinfo=datetime.timezone.utc), v)
                  for d, v in sorted(live_heights.items())]
    live_rates = {t.date(): r for t, r in cm.rate_of_change(live_dated, window=5)}
    live_end = max(live_heights)
    live_onset = get_stable_onset(live_rates, live_end)
    live_dates, live_triples, live_y0 = build_sequence(live_heights, live_harney, live_monroe, live_rates,
                                                         live_onset, live_end)
    if len(live_triples) < 2:
        print('Not enough live Harney/Monroe/Jesup overlap since onset to build a comparison curve '
              '- skipping this cycle.')
        _remove_stale_jeffrey_png()
        return
    live_days_back = (today - live_onset).days
    print(f'Live event onset: {live_onset.isoformat()} ({live_days_back} days ago) - '
          f'{len(live_triples)}-point curve')

    # --- Build each named storm's own onset-to-(crest+post-crest) curve ----------------------
    candidates = []
    crest_date_by_label = {}
    for label, crest_date in cm.storm_crest_dates().items():
        crest_date_by_label[label] = crest_date
        onset = find_onset(rates_hist, crest_date)
        end = min(crest_date + datetime.timedelta(days=STORM_POST_CREST_DAYS), max(heights))
        dates, triples, y0 = build_sequence(heights, harney_d, monroe_d, rates_hist, onset, end)
        # Sanity check, not just an optimization: a storm's own recorded crest height should BE
        # (near enough) the highest point in its own onset-to-crest+10 window - if it's off by a
        # lot, storm_rate_markers()'s crest-date lookup (closest-level-match within that storm's
        # calendar year, not ordered chronologically) found the wrong day. Confirmed live: Nicole
        # 2022's recorded crest date landed 2.1 ft below its own window's real peak - because that
        # date actually falls in the middle of IAN's (the prior, much bigger 2022 storm) long
        # recession, which happens to cross Nicole's own recorded height by coincidence. Using that
        # day as an "onset" pulled in Ian's tail end as if it were Nicole's own rise - a bad analog
        # for entirely different reasons than genuine curve dissimilarity, so it's excluded here
        # rather than left for DTW to (mis)score.
        if triples and max(heights[d] for d in dates) - heights[crest_date] > CREST_SANITY_TOLERANCE_FT:
            print(f'  {label}: recorded crest height sits {max(heights[d] for d in dates) - heights[crest_date]:.2f} ft '
                  f'below its own window\'s real peak - likely contamination from a different nearby '
                  f'event; excluded as a candidate.')
            continue
        candidates.append((label, dates, triples, y0))

    storm_label, day_map, dtw_dist, y0_diff, combined = find_storm_analog(
        live_dates, live_triples, live_y0, candidates)
    if storm_label is None:
        print('No named storm had a usable Harney/Monroe/Jesup curve to compare against - '
              'skipping this cycle.')
        _remove_stale_jeffrey_png()
        return
    print(f'Matched historical analog: {storm_label} '
          f'(DTW curve distance {dtw_dist:.3f}, antecedent-stage diff {y0_diff:.3f} ft, combined score {combined:.3f})')

    ft_per_inch = fit_rain_to_level(heights, rain_hist)
    print(f'  rain-to-level factor: {ft_per_inch:+.4f} ft per inch of daily rain')

    # --- Alignment: peak-to-peak once OUR OWN crest is confirmed, DTW-warped curve match until
    # then (user-requested rework - the original always anchored "today" to whichever historical
    # day the open-end DTW happened to land on, which answers "what does the matched curve's shape
    # say happens next" but NOT "how far from peak are we"/"how fast will this recede", since that
    # anchor day could sit anywhere on the historical curve relative to ITS OWN crest, including
    # well past it. See get_stable_peak()'s docstring for why the peak, once confirmed, is STICKY
    # rather than re-derived every cycle.):
    live_peak_date, already_peaked = get_stable_peak(live_dates, live_heights)
    if already_peaked:
        hist_crest_date = crest_date_by_label[storm_label]
        live_peak_height = live_heights[live_peak_date]
        time_shift_days = (live_peak_date - hist_crest_date).days
        matched_equiv_day = today - datetime.timedelta(days=time_shift_days)
        offset = live_peak_height - heights[hist_crest_date]
        print(f'  our own crest: {live_peak_date.isoformat()} ({bec.ft_in(live_peak_height)}) - '
              f'aligned to {storm_label}\'s crest {hist_crest_date.isoformat()} '
              f'(peak-to-peak, not DTW-warped)')
        # PAST portion: a single FIXED calendar shift (both curves' own peak lands on the same
        # day), not the per-point DTW warp used pre-peak - once receding, what matters is a clean
        # day-for-day recession-rate comparison, which a locally-stretched warp would distort.
        past_k_to_histday = {}
        for live_date in live_dates:
            hist_day = live_date - datetime.timedelta(days=time_shift_days)
            if hist_day in heights:
                past_k_to_histday[(live_date - today).days] = hist_day
    else:
        matched_equiv_day = day_map[len(live_dates) - 1]  # the historical day aligned with TODAY
        print(f'  not yet past our own crest - curve-matched: today corresponds to '
              f'{matched_equiv_day.isoformat()}')
        offset = current_height - heights[matched_equiv_day]

        # PAST portion (k = -live_days_back..0): a WARPED overlay, not a naive fixed calendar
        # offset - for each live day, use the historical day the DTW alignment path actually
        # matched it to (see warped_day_map's docstring). Two storms running at different speeds
        # then still line up point-for-point on the chart, which a straight day-for-day calendar
        # slice can't do.
        past_k_to_histday = {}
        for i, live_date in enumerate(live_dates):
            hist_day = day_map.get(i)
            if hist_day is not None:
                past_k_to_histday[(live_date - today).days] = hist_day

    # FUTURE portion (k=1..7): real calendar continuation from matched_equiv_day (the single day
    # aligned with today) - no live data exists yet to warp against, so this borrows the matched
    # storm's own actual future, same as the original design.
    future_days = [matched_equiv_day + datetime.timedelta(days=k) for k in range(1, 8)]
    future_heights = [heights.get(d) for d in future_days]
    future_rain = [rain_hist.get(d, 0.0) for d in future_days]
    future_shifted = [h + offset if h is not None else None for h in future_heights]

    # Plotted in absolute feet+inches, same convention as every other chart in this project - per
    # explicit user reversal of an earlier relative-to-now axis (which read "+1 FT"/"-1 FT" to avoid
    # implying the height-shifted historical line was the real elevation that event reached; the
    # user decided the familiar absolute feet+inches axis is preferred after all, despite that).
    #
    # `observed_pts` (combined real+estimated, used below for arrows/nearest-lookup/crest search)
    # vs. `observed_pts_flagged` (same points, each carrying its own 'estimated' flag, for the
    # chart's single real+estimated line - draw_chart colors it per-segment via its
    # 'estimated_color' series key). The Jesup gauge can go offline for hours; estimate via the
    # Harney+Monroe formula rather than show stale data, but never blend an estimate in as if it
    # were a real reading.
    observed_pts = to_observed_points(now_series, now_utc, days_back=live_days_back)
    observed_pts_flagged = to_observed_points_flagged(jesup_triples, now_utc, days_back=live_days_back)

    def nearest_median(pts, days_ahead):
        return min(pts, key=lambda p: abs(p['days_ahead'] - days_ahead))['median']

    arrows = []
    # Past arrows (k=-live_days_back..0, the event's own onset-to-now span): seated on the REAL
    # observed line, each showing THAT DAY's OWN rain difference - live day k vs. the historical
    # analog's corresponding day, both read from rain_hist (upper-basin + local, summed - see
    # fetch_relevant_rain_daily()'s docstring - covers 1996-present in one dict, so the SAME source
    # serves both the live day and the historical one here). Briefly tried a 14-day trailing-sum
    # comparison instead (a "has it been wetter lately" read) - reverted per explicit user
    # correction: the arrows should stay single-day, just drawing on a wider SET OF LOCATIONS, not
    # a wider TIME WINDOW. Each arrow still shows only THAT DAY's OWN difference, not a running
    # cumulative total - found necessary after the user caught the arrows pointing the wrong way
    # some of the time: an earlier version used the cumulative running total to place the tip, so a
    # day with a POSITIVE rain difference could still end up with its arrow pointing DOWN (and
    # colored as if "drier") whenever the running total happened to already be negative from
    # earlier days - direction and color were following the cumulative POSITION, not that day's own
    # sign. The arrow's rain comparison is fully independent of ft_per_inch/the height axis either
    # way - see ARROW_PX_PER_INCH in build_email_charts.py for why that separation was needed (a
    # trivial and a decent rain difference used to draw nearly-identical-looking arrows once
    # squeezed onto the chart's own height scale).
    for k in sorted(past_k_to_histday):
        hist_day = past_k_to_histday[k]
        hist_val = heights.get(hist_day)
        if hist_val is None:
            continue
        rain_diff_in = rain_hist.get(today + datetime.timedelta(days=k), 0.0) - rain_hist.get(hist_day, 0.0)
        observed_val = nearest_median(observed_pts, float(k))
        arrows.append({'days_ahead': float(k), 'base_value': observed_val, 'delta_in': rain_diff_in,
                        'label': f'{rain_diff_in:+.2f} in'})

    # Projection gate (2026-12-19, user-directed): once we're past our own crest the analog is only
    # peak-aligned, so a storm that recedes at a different speed (e.g. Irma 2017 vs. this event)
    # drifts away from the real lake. Projecting from that drifted line produced a spurious ~1.5 ft
    # one-day "rise" at now - re-anchoring to today instead shifts the whole match, so rather than
    # predict from a poor match we WITHHOLD the projected line when the analog and the observed
    # level differ at "now" by more than this, and keep the analog overlay + rain differentials.
    PROJECTION_DIVERGENCE_FT = 0.5
    projection_withheld = False
    divergence_ft = 0.0
    if already_peaked and matched_equiv_day in heights:
        divergence_ft = abs((heights[matched_equiv_day] + offset) - current_height)
        projection_withheld = divergence_ft > PROJECTION_DIVERGENCE_FT
        if projection_withheld:
            print(f'  analog diverges from observed by {divergence_ft * 12:.1f} in at now '
                  f'(> {PROJECTION_DIVERGENCE_FT * 12:.0f} in) - withholding projected line, '
                  f'showing analog overlay + rain differentials only')

    cumulative = 0.0
    projected_pts = [] if projection_withheld else [{'days_ahead': 0.0, 'median': current_height}]
    for k in range(1, 8):
        idx = k - 1
        hist_val = future_shifted[idx]
        if hist_val is None:
            continue
        fcst_rain_k = rain_forecast.get(today + datetime.timedelta(days=k), 0.0)
        rain_diff_in = fcst_rain_k - future_rain[idx]  # live forecast vs. the historical analog's
                                                        # own day - both upper-basin + local, summed
        single_day_delta = rain_diff_in * ft_per_inch
        cumulative += single_day_delta  # the PROJECTED LINE's own position still needs the running
                                         # total (rain's effect compounds day over day) - only the
                                         # ARROW below uses the single day's own delta, same reason
                                         # as the past loop above.
        projected_val = hist_val + cumulative
        if not projection_withheld:
            projected_pts.append({'days_ahead': float(k), 'median': projected_val})
        arrows.append({'days_ahead': float(k), 'base_value': hist_val if projection_withheld else projected_val,
                        'delta_in': rain_diff_in,
                        'label': f'{rain_diff_in:+.2f} in'})

    historical_pts = [{'days_ahead': float(k), 'median': heights[past_k_to_histday[k]] + offset}
                       for k in sorted(past_k_to_histday) if past_k_to_histday[k] in heights]
    historical_pts += [{'days_ahead': float(k), 'median': future_shifted[k - 1]}
                        for k in range(1, 8) if future_shifted[k - 1] is not None]

    # Single combined crest marker - the highest point across OBSERVED + PROJECTED (the actual
    # "what's really happening/expected to happen" story), not the historical analog line (a
    # reference, not a forecast of this event) - shown whether the crest lands in the already-real
    # past portion or the still-projected future portion, per explicit user request ("I want that
    # displayed no matter if it is predicted or actual").
    #
    # Picking the max of the RAW observed points directly was found to sometimes pick a single
    # noisy hourly SJRWMD reading as "the crest" (caught by the user: "is that really the right
    # crest point?" - checked directly against the live telemetry and confirmed, e.g. one run's
    # readings went ...9.1995, 9.2155, 9.2112... - a lone +0.016ft blip, almost certainly ordinary
    # sensor noise, not a real physical peak - picked over the surrounding, more representative
    # readings simply because it was the single highest raw number). Smoothing the OBSERVED series
    # first (chart_markers.smooth_series, the same "average at least 3 datapoints" convention
    # already used for rate-of-change) picks the time index of a genuine, sustained local high
    # instead of a one-point spike - but the point actually DISPLAYED is still that index's real,
    # unsmoothed value (a true reading that really happened), not a smoothed/fabricated number.
    obs_medians = [pt['median'] for pt in observed_pts]
    obs_smoothed = cm.smooth_series(obs_medians, window=5)
    best_obs_idx = max(range(len(observed_pts)), key=lambda i: obs_smoothed[i])
    crest_candidates = [observed_pts[best_obs_idx]] + projected_pts
    crest_pt = max(crest_candidates, key=lambda p: p['median'])
    crest_dt = anchor_eastern + datetime.timedelta(days=crest_pt['days_ahead'])
    crest_native = crest_pt['median'] + p.JESUP_LKJF1_NATIVE_OFFSET
    crest_marker = {'days_ahead': crest_pt['days_ahead'], 'value': crest_pt['median'],
                     'label': (f"Crest {bec.ft_in(crest_pt['median'])}\n"
                               f"({crest_native:.2f} ft LKJF1 native)\n"
                               f"{fmt_dt_label(crest_dt)}")}
    print(f"  crest: {bec.ft_in(crest_pt['median'])} ({crest_native:.2f} ft LKJF1 native) at {fmt_dt_label(crest_dt)}")

    alignment_note = 'peak-aligned' if already_peaked else 'curve-matched'
    analog_label = f'Historical analog ({storm_label}, {alignment_note}, height-shifted)'
    series = [
        {'points': historical_pts, 'line_color': (150, 150, 150), 'label': analog_label},
        {'points': observed_pts_flagged, 'line_color': bec.INK, 'estimated_color': ds.ESTIMATED_COLOR,
         'label': f'Observed (past {live_days_back} days, since onset)',
         'estimated_label': 'Observed — ESTIMATED (gauge offline, Harney+Monroe formula)'},
    ]
    if not projection_withheld:
        series.append({'points': projected_pts, 'line_color': bec.P2_LINE, 'dashed': True, 'anchor_dot': False,
                       'label': 'Projected (analog + rain adjustment)'})
    # Explains the rain arrows + crest dot, which otherwise have no legend entry of their own (they
    # aren't plotted series) - added per explicit user request after the chart shipped without one.
    legend_extra = [
        {'line_color': bec.ARROW_WETTER, 'label': 'Arrow up = wetter than analog that day (in)'},
        {'line_color': bec.ARROW_DRIER, 'label': 'Arrow down = drier than analog that day (in)'},
        {'line_color': cm.STORM_COLOR, 'label': 'Crest (actual or predicted)'},
    ]
    if projection_withheld:
        legend_extra.append({'line_color': (150, 150, 150),
                             'label': f'Projection withheld: analog is {divergence_ft * 12:.0f} in off observed now'})
    bec.draw_chart_both(JEFFREY_PNG, 'Historical Storm Match Model', series, anchor_eastern,
                    arrows=arrows, show_backward_ticks=True, crest_marker=crest_marker,
                    legend_extra=legend_extra, show_now_line=True)
    print('wrote jeffrey_predictor.png')

if __name__ == '__main__':
    # Fails SOFTLY, same convention as build_correction_charts.py: this chart is a nice-to-have
    # addition, not core forecast data - a real failure here (a network hiccup, a parsing edge
    # case) should cost this one chart, not the whole scheduled email.
    try:
        main()
    except Exception as e:
        print(f'  Historical Storm Match Model failed, continuing without it: {e}')
