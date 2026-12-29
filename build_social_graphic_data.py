"""Builds the data for the social-media share graphic: NWS-only block (observed anchor + NWS
forecast trajectory, median + percentile band), all NAVD88, with the y-domain allowed to expand
beyond the natural padded range (in either direction, independently) if doing so brings an
additional historical storm-peak reference line into view.

The expansion allowance is PROPORTIONAL to the natural range, not a flat number - a flat 1 ft
allowance (the first version of this script) let the real forecast trend get visually flattened
into a thin band whenever the forecast's own day-to-day variation was small (a normal, quiet-
conditions case for this slow lake, not an edge case): real data occupying only ~27% of the
plotted height reads as "flatlined" even though the data itself is fine. Tuned empirically
(tune_expansion_cap.py) against a real quiet-conditions pull: a flat 1 ft cap pulled in 3 storm
peaks at 27% occupancy; capping each side's expansion at 0.6x the natural (padded) span instead
pulls in just the single most relevant peak (Ian, this record's biggest flood) at ~55% occupancy
- a much more legible chart that still shows real historical context. Scales with conditions
instead of fighting them: during an actual storm, the forecast's own natural span is already
much larger, so the same 0.6x rule naturally allows more absolute room without needing a special
case. A 1 ft absolute ceiling is kept as an outer safety bound either way."""
import json, datetime, os, sys
import data_store as ds

# Both the cross-step input (fan_chart_data.json) and this step's own output live in the sibling
# dashboard/ checkout, not this forecast/ repo - anchored to this script's own location.
DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dashboard')

# Previous-forecast overlay - per explicit user request ("overlay the previous prediction over the
# real data so it's clear how accurate they've been"), lets a viewer see at a glance how the
# forecast issued last cycle compares to what actually happened since. Same persisted-history
# pattern build_correction_charts.py already uses for its own previous-vs-actual-vs-new charts
# (HISTORY_PATH under the gitignored cache dir, MAX_GAP guard against a stale baseline after a long
# dormancy - see that file's own comments for the full story of why 14 days and why a stale history
# is treated as "no history" rather than compared against), applied here to the social card's own
# NWS-translated-to-Jesup series specifically (the Harney/Monroe-native history that file keeps
# is a different series - this card plots in Jesup space, not either gauge's own native stage).
HISTORY_PATH = os.path.join(ds.FORECAST_DIR, 'social_card_forecast_history.json')
MAX_GAP = datetime.timedelta(days=14)

def load_history():
    try:
        return json.load(open(HISTORY_PATH))
    except FileNotFoundError:
        return None

def save_history(issued_iso, points):
    """points: list of {'date', 'median'} - the current cycle's NWS-translated Jesup forecast,
    saved as next cycle's 'previous forecast' baseline."""
    json.dump({'issued': issued_iso, 'points': points}, open(HISTORY_PATH, 'w'), indent=1)

# Live model selection - per explicit user request: not a one-time static switch based on this
# project's own historical backtest (Personal 2.0 wins there too, see AGENTS.md, but that's a
# different question), but a CONTINUOUSLY re-evaluated live comparison during the current event
# itself - "as soon as we have real data for the current storm... use the better performing one."
# Reuses the exact same saved-trajectory/resolve-against-reality mechanism the previous-forecast
# overlay above already established, just for BOTH models and accumulated into a rolling log
# instead of being discarded after one cycle's display.
P2_HISTORY_PATH = os.path.join(ds.FORECAST_DIR, 'social_card_forecast_history_p2.json')
SELECTOR_LOG_PATH = os.path.join(ds.FORECAST_DIR, 'model_selector_log.json')
ROLLING_WINDOW_DAYS = 10   # how far back a comparison still counts as "the current situation"
MIN_RESOLVED_FOR_SWITCH = 3  # don't switch off the NWS default on one or two noisy data points

def load_p2_history():
    try:
        return json.load(open(P2_HISTORY_PATH))
    except FileNotFoundError:
        return None

def save_p2_history(issued_iso, points):
    json.dump({'issued': issued_iso, 'points': points}, open(P2_HISTORY_PATH, 'w'), indent=1)

def load_selector_log():
    try:
        return json.load(open(SELECTOR_LOG_PATH))
    except FileNotFoundError:
        return []

def save_selector_log(entries):
    json.dump(entries, open(SELECTOR_LOG_PATH, 'w'), indent=1)

def resolved_mean_abs_error(hist, anchor_dt, actual_by_date, min_days_shown):
    """Given a saved {'issued', 'points'} history (either model's), returns the mean absolute
    error (ft) of whichever of its points have now resolved (days_ahead <= 0, within the chart's
    own visible trailing window) against the real trailing-history line - or None if nothing has
    resolved yet this cycle (first run, or no new real data since the forecast was saved)."""
    if hist is None:
        return None
    errs = []
    for pt in hist['points']:
        pt_dt = datetime.datetime.fromisoformat(pt['date'].replace('Z', '+00:00'))
        days_ahead = (pt_dt - anchor_dt).total_seconds() / 86400.0
        if not (min_days_shown <= days_ahead <= 0):
            continue
        # match to the nearest real observed point within 3h - same tolerance convention used
        # elsewhere in this project for matching across independently-timestamped series.
        nearest = min(actual_by_date, key=lambda d: abs((d - pt_dt).total_seconds()), default=None)
        if nearest is None or abs((nearest - pt_dt).total_seconds()) > 3 * 3600:
            continue
        errs.append(abs(pt['median'] - actual_by_date[nearest]))
    return sum(errs) / len(errs) if errs else None

def choose_active_model(nws_err_today, p2_err_today, generated_at_iso):
    """Appends today's resolved error (if any) to the rolling log, prunes it to ROLLING_WINDOW_
    DAYS, and returns (active_model, reason_str). Defaults to 'nws' (today's status quo) whenever
    there isn't yet enough same-event data to say otherwise - this is deliberately conservative:
    the point is to switch TO whichever model is winning the CURRENT situation, not to assume
    Personal 2.0 wins because it usually has historically (a different, already-answered
    question - see AGENTS.md)."""
    log = load_selector_log()
    if nws_err_today is not None or p2_err_today is not None:
        log.append({'date': generated_at_iso, 'nws_err': nws_err_today, 'p2_err': p2_err_today})
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=ROLLING_WINDOW_DAYS)
    log = [e for e in log if datetime.datetime.fromisoformat(e['date'].replace('Z', '+00:00')) >= cutoff]
    save_selector_log(log)

    paired = [(e['nws_err'], e['p2_err']) for e in log if e['nws_err'] is not None and e['p2_err'] is not None]
    if len(paired) < MIN_RESOLVED_FOR_SWITCH:
        return 'nws', f'default (only {len(paired)} comparable recent comparisons, need {MIN_RESOLVED_FOR_SWITCH})'
    nws_avg = sum(n for n, p in paired) / len(paired)
    p2_avg = sum(p for n, p in paired) / len(paired)
    if p2_avg < nws_avg:
        return 'personal2', (f'Personal 2.0 more accurate over the last {len(paired)} comparisons - '
                              f'avg error Personal 2.0 {p2_avg*12:.1f}in vs NWS {nws_avg*12:.1f}in')
    return 'nws', (f'NWS more accurate over the last {len(paired)} comparisons - '
                   f'avg error NWS {nws_avg*12:.1f}in vs Personal 2.0 {p2_avg*12:.1f}in')

# Real trailing history, back to the START OF THE PREVIOUS (Eastern) CALENDAR DAY - so a reader
# sees where the level has actually BEEN, not just a single "current level" dot with no sense of
# recent motion - matching the convention the correction charts already use (a real actual-data
# line leading up to "now", not just a point). A calendar-day boundary (not a fixed duration) by
# explicit request, so the window's start is always "midnight, yesterday" regardless of what time
# of day this runs - a fixed N-hour window would instead drift earlier/later within yesterday
# depending on generation time, which isn't what "the previous day" means.
#
# UNIFIED DATA SOURCE (previously card-only): originally fetched here and threaded through ONLY to
# social_graphic_data.json, leaving email_social_card.py working off fan_chart_data.json's own
# `points` alone - which has exactly ONE 'observed' point (the current reading), not this richer
# trailing history. That gap meant the email/push path could never discover an earlier, HIGHER
# observed point the way the social card could - a real, caught-live inconsistency between the two
# surfaces (the card correctly found a historical peak the email had no way to see). Pulled out
# into augmented_points() so every consumer of "real trailing history + forecast, as one list of
# points" calls the exact same function instead of maintaining separate copies that can drift.
def _to_eastern_shifted(dt_utc):
    """dt_utc + the US Eastern DST offset for that date - NOT a real tz-aware conversion (the
    result's .tzinfo is still UTC), just shifted so .year/.month/.day read as the Eastern calendar
    date, same convention build_social_graphic_image.py's own to_eastern() uses for its midnight-
    tick generation."""
    year = dt_utc.year
    def nth_sunday(month, n):
        d = datetime.date(year, month, 1)
        first_sunday = d + datetime.timedelta(days=(6 - d.weekday()) % 7)
        return first_sunday + datetime.timedelta(weeks=n - 1)
    dst_start, dst_end = nth_sunday(3, 2), nth_sunday(11, 1)
    is_dst = dst_start <= dt_utc.date() < dst_end
    return dt_utc + datetime.timedelta(hours=-4 if is_dst else -5)

def forecast_points_for(data, active_model):
    """The full forecast trajectory for whichever model is currently active - Personal 2.0's own
    full series lives in `points_p2_full` (computed every cycle regardless of which model the card
    is showing - see build_fan_chart_data.py), NWS's in the 'nws'-sourced subset of `points`."""
    if active_model == 'personal2':
        return [p for p in data['points_p2_full'] if p['source'] == 'personal2']
    return [p for p in data['points'] if p['source'] == 'nws']

def real_trailing_points(data):
    """Just the real/estimated trailing-history + current-anchor points - independent of which
    forecast model is active, so the live model-selection decision (which needs these to resolve
    past forecasts against reality) can be made BEFORE deciding which forecast to attach."""
    anchor_pt = next(pt for pt in data['points'] if pt['source'] == 'observed')
    anchor_dt = datetime.datetime.fromisoformat(anchor_pt['date'].replace('Z', '+00:00'))
    anchor_eastern = _to_eastern_shifted(anchor_dt)
    prev_day_start_eastern = datetime.datetime(anchor_eastern.year, anchor_eastern.month, anchor_eastern.day,
                                                tzinfo=anchor_dt.tzinfo) - datetime.timedelta(days=1)
    trail_start = prev_day_start_eastern - (anchor_eastern - anchor_dt)
    trail_triples = ds.jesup_with_fallback()
    trail_points = [
        {'date': dt.isoformat(), 'days_ahead': round((dt - anchor_dt).total_seconds() / 86400.0, 4),
         'median': round(height, 3), 'source': 'observed', 'estimated': est}
        for dt, height, est in trail_triples
        if trail_start <= dt < anchor_dt
    ]
    return trail_points + [p for p in data['points'] if p['source'] == 'observed']

def augmented_points(data, forecast_pts):
    """Real trailing history + current anchor, plus whichever model's forecast trajectory is
    passed in - both already in ascending days_ahead order, so a plain concatenation preserves
    chronological order without needing a separate sort."""
    return real_trailing_points(data) + forecast_pts

PEAK_LOOKBACK_DAYS = 14
def true_recent_peak(data, forecast_pts, lookback_days=PEAK_LOOKBACK_DAYS):
    """The true highest Jesup reading in the last `lookback_days` of REAL history, combined with
    the currently-active model's own future points (so a still-genuinely-rising case is still
    found too).
    DELIBERATELY SEPARATE from augmented_points()'s own ~1.5-day trailing window, which exists only
    to give the CHART a bit of recent visual context, not to reliably find "the peak so far" - a
    real bug caught live: the short window reported a lesser local max (9.165 ft, 34.5 hours back)
    as "the peak" while the TRUE recent high (9.231 ft, a full inch higher) sat 3+ days earlier,
    outside that window entirely. This basin's floods resolve over days, not hours - 14 days
    comfortably covers a full event (consistent with this project's own STORM_POST_CREST_DAYS=10
    convention elsewhere). Returns the single highest point's own dict ('median', 'date', 'source',
    'estimated' where applicable)."""
    anchor_pt = next(p for p in data['points'] if p['source'] == 'observed')
    anchor_dt = datetime.datetime.fromisoformat(anchor_pt['date'].replace('Z', '+00:00'))
    # 2026-12-29 fix: a fixed 14-day window MISSED this event's real crest (9.23 ft on 12/1 - 28 days earlier), so
    # every card/email/push said "peak so far 8 FT 6 IN". While a flood event is active (build_jeffrey_predictor's
    # onset state) the window now reaches back to the event's onset, and the highest reading seen so far is also
    # remembered on disk, because the live Jesup series cache only keeps ~35 days of readings.
    onset = _active_event_onset(anchor_dt.date())
    if onset is not None:
        lookback_days = max(lookback_days, (anchor_dt.date() - onset).days + 1)
    cutoff = anchor_dt - datetime.timedelta(days=lookback_days)
    trail_triples = ds.jesup_with_fallback()  # same cached call augmented_points() makes - a
                                                # second call here just hits data_store's own cache,
                                                # not a second real network fetch
    candidates = [
        {'date': dt.isoformat(), 'days_ahead': round((dt - anchor_dt).total_seconds() / 86400.0, 4),
         'median': round(height, 3), 'source': 'observed', 'estimated': est}
        for dt, height, est in trail_triples
        if cutoff <= dt <= anchor_dt
    ]
    if onset is not None:
        candidates = _merge_remembered_event_peak(onset, candidates, anchor_dt)
    return max(candidates + forecast_pts, key=lambda p: p['median'])

EVENT_PEAK_STATE_PATH = os.path.join(ds.FORECAST_DIR, 'event_peak_state.json')

def _active_event_onset(today):
    """Onset date of the currently active flood event per build_jeffrey_predictor's persisted state (same
    staleness rule it uses: not seen for > 3 days = no active event), or None."""
    try:
        st = json.load(open(os.path.join(ds.FORECAST_DIR, 'jeffrey_onset_state.json')))
        if (today - datetime.date.fromisoformat(st['last_seen'])).days > 3:
            return None
        return datetime.date.fromisoformat(st['onset'])
    except Exception:
        return None

def _merge_remembered_event_peak(onset, candidates, anchor_dt):
    """Keeps the highest real reading seen during this event across runs (the live series cache forgets old
    readings) and returns candidates plus that remembered peak."""
    best = max(candidates, key=lambda p: p['median'], default=None)
    saved = None
    try:
        st = json.load(open(EVENT_PEAK_STATE_PATH))
        if st.get('onset') == onset.isoformat():
            saved = st['peak']
    except Exception:
        pass
    if saved and (best is None or saved['median'] > best['median']):
        best = dict(saved, days_ahead=round((datetime.datetime.fromisoformat(saved['date']) - anchor_dt).total_seconds() / 86400.0, 4))
        candidates = candidates + [best]
    if best is not None:
        try:
            json.dump({'onset': onset.isoformat(), 'peak': {k: best[k] for k in ('date', 'median', 'source', 'estimated')}},
                      open(EVENT_PEAK_STATE_PATH, 'w'))
        except Exception:
            pass
    return candidates

if __name__ == '__main__':
    # Which model's forecast this run renders - per explicit user decision, the email's own PRIMARY
    # cards no longer follow the live rolling comparison below; they always show Personal 2.0,
    # with an NWS-forced run (this script invoked with 'nws') producing a separate data file for
    # the email's own end-of-message reference section. choose_active_model()'s live-selector
    # mechanism is kept running either way (see the 'personal2' branch below) since it's already
    # validated/documented (AGENTS.md) and useful to keep feeding for future research, even though
    # its pick is no longer what gets displayed.
    forced_model = sys.argv[1] if len(sys.argv) > 1 else 'personal2'
    assert forced_model in ('nws', 'personal2'), f'unknown model {forced_model!r}'
    out_suffix = '' if forced_model == 'personal2' else '_nws'

    data = json.load(open(os.path.join(DASHBOARD_DIR, 'fan_chart_data.json')))
    storm_peaks = data['storm_peaks']

    real_pts = real_trailing_points(data)
    anchor_pt = next(p for p in data['points'] if p['source'] == 'observed')
    anchor_dt = datetime.datetime.fromisoformat(anchor_pt['date'].replace('Z', '+00:00'))
    min_days_shown = min(p['days_ahead'] for p in real_pts)
    actual_by_date = {datetime.datetime.fromisoformat(p['date'].replace('Z', '+00:00')): p['median'] for p in real_pts}

    nws_hist = load_history()
    p2_hist = load_p2_history()
    if forced_model == 'personal2':
        # Only the primary run updates the rolling log - the secondary NWS-forced run (same cycle,
        # same underlying data) would otherwise double-append the same day's comparison.
        nws_err_today = resolved_mean_abs_error(nws_hist, anchor_dt, actual_by_date, min_days_shown)
        p2_err_today = resolved_mean_abs_error(p2_hist, anchor_dt, actual_by_date, min_days_shown)
        live_pick, live_pick_reason = choose_active_model(nws_err_today, p2_err_today, data['generated_at'])
        print(f'  live selector comparison (kept for research, see AGENTS.md) would pick: {live_pick} ({live_pick_reason})')

    active_model = forced_model
    active_model_reason = (
        "Fixed to Personal 2.0 per explicit user decision - not following the live rolling "
        "comparison above (see AGENTS.md)"
        if forced_model == 'personal2' else
        "NWS's own forecast, shown here for reference/comparison at the end of the email"
    )
    print(f'  active model: {active_model} ({active_model_reason})')

    forecast_pts = forecast_points_for(data, active_model)
    points = augmented_points(data, forecast_pts)
    true_peak = true_recent_peak(data, forecast_pts)

    # Previous-forecast overlay (see HISTORY_PATH above for the full rationale) - now shows the
    # ACTIVE model's own previous cycle (keyed off that model's own issuance identity: NWS's
    # Harney issuance timestamp, or Personal 2.0's own reference bin - same identity
    # build_correction_charts.py already uses for the latter) - a stale/missing/unchanged history
    # means nothing to overlay this cycle (first run, a long dormancy, model just switched, or
    # simply no new issuance yet) - never an error, same quiet-skip convention used throughout.
    active_hist = p2_hist if active_model == 'personal2' else nws_hist
    issued_now = data['points_p2_full'][0]['date'] if active_model == 'personal2' else data['nws_issued_harney']

    previous_forecast, previous_forecast_issued = [], None
    if active_hist is not None:
        now = datetime.datetime.now(datetime.timezone.utc)
        issued_dt = datetime.datetime.fromisoformat(active_hist['issued'].replace('Z', '+00:00'))
        if now - issued_dt > MAX_GAP:
            print(f'  previous social-card forecast is stale ({(now - issued_dt).days}d old) - '
                  f'reseeding baseline instead of overlaying it')
        elif active_hist['issued'] == issued_now:
            pass  # no new issuance since last cycle - nothing new to overlay yet
        else:
            previous_forecast_issued = active_hist['issued']
            for pt in active_hist['points']:
                pt_dt = datetime.datetime.fromisoformat(pt['date'].replace('Z', '+00:00'))
                days_ahead = (pt_dt - anchor_dt).total_seconds() / 86400.0
                # Only the portion that's NOW IN THE PAST relative to today's anchor - that's the
                # whole point (compare what was predicted against what the real trailing-history
                # line already shows happened) - and not further back than the chart's own visible
                # trailing window, so the overlay never extends off the left edge of the plot.
                if min_days_shown <= days_ahead <= 0:
                    previous_forecast.append({'date': pt['date'], 'days_ahead': round(days_ahead, 4),
                                               'median': pt['median']})

    # Always save BOTH models' current trajectories regardless of which is active - next cycle's
    # comparison needs both, not just the one currently being shown.
    nws_pts_now = [{'date': p['date'], 'median': p['median']} for p in data['points'] if p['source'] == 'nws']
    save_history(data['nws_issued_harney'], nws_pts_now)
    p2_pts_now = [{'date': p['date'], 'median': p['median']} for p in data['points_p2_full'] if p['source'] == 'personal2']
    save_p2_history(data['points_p2_full'][0]['date'], p2_pts_now)

    # Real bug, user-caught: the y-domain used to come from ONLY the currently-active model's own
    # points, computed independently in each of this script's two per-cycle invocations ('personal2'
    # and 'nws' are separate subprocess runs, each writing its own social_graphic_data*.json) - so
    # the NWS and Wooley model social cards could end up on dramatically different scales whenever
    # one model's own forecast band happened to be wider/narrower than the other's at that moment,
    # even though the two cards are explicitly meant to sit side by side as a direct comparison (see
    # email_social_card.py's end-of-email pairing). Both models' own forecast trajectories live in
    # `data` regardless of which one this particular run is rendering, so the fix costs nothing
    # extra to fetch - just include both in the domain calculation so every run (either model) lands
    # on the identical y_min/y_max; which model's LINE actually gets drawn is unaffected.
    both_models_pts = real_pts + forecast_points_for(data, 'nws') + forecast_points_for(data, 'personal2')
    vals = [p['median'] for p in both_models_pts] + [p[k] for p in both_models_pts if 'p05' in p for k in ('p05', 'p95')]
    raw_min, raw_max = min(vals), max(vals)
    pad = (raw_max - raw_min) * 0.15 or 0.5
    y_min, y_max = raw_min - pad, raw_max + pad
    nat_span = y_max - y_min

    EXPAND_CAP = min(1.0, 0.6 * nat_span)
    candidates_below = [sp['value'] for sp in storm_peaks if y_min - EXPAND_CAP <= sp['value'] < y_min]
    candidates_above = [sp['value'] for sp in storm_peaks if y_max < sp['value'] <= y_max + EXPAND_CAP]
    # The peak IS the edge - no added margin beyond it (the user's explicit call: "no extra space
    # needed"). The chart's own pixel-space margin (not a data-domain pad) keeps the dashed line and
    # its label from touching the plot border.
    if candidates_below:
        y_min = min(candidates_below)
    if candidates_above:
        y_max = max(candidates_above)

    out = {
        'true_peak': true_peak,
        'generated_at': data['generated_at'],
        'last_jesup': data['last_jesup'],
        'last_jesup_time': data['last_jesup_time'],
        'nws_issued_harney': data['nws_issued_harney'],
        'nws_hefs_points_used': data['nws_hefs_points_used'],
        'nws_hefs_points_total': data['nws_hefs_points_total'],
        'active_model': active_model,
        'active_model_reason': active_model_reason,
        'active_model_issued': issued_now,
        'points': points,
        'previous_forecast': previous_forecast,
        'previous_forecast_issued': previous_forecast_issued,
        'storm_peaks': storm_peaks,
        'y_min': round(y_min, 2),
        'y_max': round(y_max, 2),
    }
    out_path = os.path.join(DASHBOARD_DIR, f'social_graphic_data{out_suffix}.json')
    json.dump(out, open(out_path, 'w'), indent=1)
    print(f'wrote {out_path}: {len(points)} points, y-domain [{y_min:.2f}, {y_max:.2f}], '
          f'previous-forecast overlay: {len(previous_forecast)} points')
    print('storm peaks in range:', [sp['label'] for sp in storm_peaks if y_min <= sp['value'] <= y_max])
