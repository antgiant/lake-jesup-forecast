import json, datetime, os, time, urllib.error
import predict_jesup_crest as p
import predict_jesup_personal2 as p2
import hefs_parse
import data_store as ds

# Anchored to this script's own location (not cwd) so it works regardless of invocation directory.
# Reference data (translation_rmse_by_lag.json etc.) lives alongside this script, inside forecast/;
# generated output (fan_chart_data.json) goes to the sibling dashboard/ checkout, never back into
# forecast/ itself - see AGENTS.md's forecast/dashboard split for the full rationale.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DASHBOARD_DIR = os.path.join(os.path.dirname(BASE_DIR), 'dashboard')

def _retry(fn, attempts=3, delay=1.0):
    """Same retry-with-backoff convention used everywhere else live fetches happen in this
    project (predict_jesup_personal2._retry, flood_alert.py/flood_alert_standalone.py's _retry) -
    this script was the one place that called fetch functions directly with no wrapper at all,
    which is exactly why a transient USGS connection reset crashed a run outright instead of
    quietly retrying (confirmed live 2026-11-24)."""
    last_exc = None
    for i in range(attempts):
        try:
            return fn()
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            last_exc = e
            if i < attempts - 1:
                time.sleep(delay * (i + 1))
    raise last_exc

translation_rmse_curve = {int(k): v for k, v in json.load(open(os.path.join(BASE_DIR, 'translation_rmse_by_lag.json'))).items()}
_translation_rmse_max_lag = max(translation_rmse_curve)
def translation_rmse(days_ahead):
    """Lead-time-dependent translation-step error, NOT the flat global/unconditional RMSE
    (NORMAL_RMSE=0.155 ft) this project uses elsewhere as a same-day fit-quality reference. That
    flat number mixes residuals across all 28 years/conditions with no per-point bias correction -
    wrong to add as a constant floor on top of a forecast that starts from a LIVE bias correction
    anchored to today's exact observed Jesup level. check_translation_error_growth.py measured the
    real quantity instead: bias-correct at a reference day, then see how fast predict(harney,
    monroe)+bias's residual against the REAL (not forecasted) Harney/Monroe/Jesup grows as days
    pass - isolating the translation model's own local-curvature error from Harney/Monroe forecast
    uncertainty (which HEFS already covers separately). Starts at 0.0 (bias correction makes the
    anchor day exact by construction) and grows smoothly to ~0.086 ft by day 14 - much smaller
    than 0.155 near-term, which is exactly why combining the old flat constant with HEFS's own
    (genuinely tiny near-term) uncertainty made the chart's NWS band look flat for the first ~2.5
    days regardless of what HEFS actually showed."""
    lo = max(0, min(_translation_rmse_max_lag, int(round(days_ahead))))
    return translation_rmse_curve[lo]

Z = {'p05': -1.645, 'p25': -0.674, 'p50': 0.0, 'p75': 0.674, 'p95': 1.645}

# Actual Jesup crest levels for this project's validated historical storms (jesup_daily ground
# truth, same peak-finding convention backtest_personal2.py uses: max level within a +/-10 day
# window around each storm's landfall/impact date). Drawn on the chart as reference lines only
# when a storm's peak falls within whatever range is currently being plotted.
# Frances/Jeanne 2004 added after a full-record rescan turned them up missing (Jeanne's 6.70 ft
# Oct 2-4 peak ranks between Nicole and Milton) - two separate entries because the daily trace
# shows two distinct local maxima three weeks apart (Frances' Sept 14-18 plateau, then Jeanne
# compounding on already-saturated ground), the same pattern this list already treats as two
# entries for Ian/Nicole 2022 rather than merging them into one.
STORM_PEAKS = [
    {'label': 'Frances 2004', 'value': 6.01},
    {'label': 'Jeanne 2004', 'value': 6.70},
    {'label': 'TS Fay 2008', 'value': 7.52},
    {'label': 'Irma 2017', 'value': 7.00},
    {'label': 'Ian 2022', 'value': 8.74},
    {'label': 'Nicole 2022', 'value': 6.63},
    {'label': 'Milton 2024', 'value': 6.75},
]

# Auto-detect new storm/flood peaks so this list doesn't need a hand edit every time one happens.
# Only scans dates after the last hand-curated entry's year (Milton, 2024) - the 5 entries above
# are never touched or re-matched, so there's no risk of this double-counting or relabeling them.
NEW_PEAK_THRESHOLD_FT = 6.0  # just under Nicole 2022 (6.63 ft, this list's current lowest entry) -
                             # ~p97-98 of the full 1996-2026 daily record (p99 = 6.62 ft), rare
                             # enough that crossing it is itself notable, not routine high water.
LAST_HAND_CURATED_YEAR = 2024  # Milton

def _thanksgiving(year):
    """4th Thursday of November."""
    d = datetime.date(year, 11, 1)
    seen = 0
    while True:
        if d.weekday() == 3:
            seen += 1
            if seen == 4:
                return d
        d += datetime.timedelta(days=1)

def _auto_peak_label(peak_date):
    """Date-based label for an auto-detected peak - within +/-10 days of that year's Thanksgiving,
    else a plain 'Mon YYYY'. The 2026 case gets the '("Kyle")' suffix because media (CNN, Fox
    Weather, weather.com) widely floated that name for this exact system while NHC was tracking
    it, even though formation odds dropped to ~10% and NHC never issued advisories or made it
    official - see AGENTS.md for the full check. Not generalized to other years: there's no way to
    know in advance whether some future Thanksgiving-week event will get a media-speculated name
    at all, let alone which one."""
    tg = _thanksgiving(peak_date.year)
    if abs((peak_date - tg).days) <= 10:
        if peak_date.year == 2026:
            return 'Thanksgiving 2026 ("Kyle")'
        return f'Thanksgiving {peak_date.year}'
    return peak_date.strftime('%b %Y')

def detect_new_storm_peaks(threshold=NEW_PEAK_THRESHOLD_FT, after_year=LAST_HAND_CURATED_YEAR):
    """Scan the full daily Jesup record for contiguous episodes (gap <=3 days) after `after_year`
    whose level crosses `threshold`, same episode/local-max convention used elsewhere in this
    project (storm_history_check.py, check_bucket_independence.py per AGENTS.md). Returns one
    {'label', 'value'} per episode that has actually CRESTED - skips an episode whose peak-so-far
    is still the most recent day in the whole record, since that's indistinguishable from "still
    rising, hasn't turned the corner yet" (a real crest requires at least one later day confirming
    the level came back down). A still-rising event therefore produces no chart marker at all
    until it genuinely peaks, rather than showing a line that would keep creeping upward run over
    run.

    Uses data_store.jesup_harney_daily() (self-extending: seeds from jesup_harney_merged.csv, then
    fills forward with live+estimated data) rather than reading that CSV directly - a real bug
    caught live: the static CSV alone stops 2026-11-20, 10 days before the actual 2026 flood's own
    crest (~2026-11-30), so a raw-CSV read would never see this event's peak at all, no matter how
    long it's been over since. Same root cause as the stale-backtest-data bug already fixed this
    project's way through (see AGENTS.md) - a static snapshot file with no connection to the live
    pipeline, caught again at a second, independent call site."""
    daily = {d: v for d, v in ds.jesup_harney_daily().items() if d.year > after_year}
    if not daily:
        return []
    last_date = max(daily)
    episodes, cur = [], []
    for d in sorted(daily):
        if daily[d] >= threshold:
            if cur and (d - cur[-1]).days > 3:
                episodes.append(cur)
                cur = []
            cur.append(d)
        elif cur:
            episodes.append(cur)
            cur = []
    if cur:
        episodes.append(cur)
    found = []
    for ep in episodes:
        peak_date = max(ep, key=lambda d: daily[d])
        if peak_date == last_date:
            continue  # still rising (or this IS the latest reading) - not a confirmed crest yet
        label = _auto_peak_label(peak_date)
        if any(p['label'] == label for p in found):
            continue
        found.append({'label': label, 'value': round(daily[peak_date], 2)})
    return found

_new_peaks = detect_new_storm_peaks()
if _new_peaks:
    print('Auto-detected new storm peak(s):', _new_peaks)
    STORM_PEAKS.extend(_new_peaks)

rmse_curve_p2 = {int(k): v for k, v in json.load(open(os.path.join(BASE_DIR, 'per_horizon_rmse_personal2.json'))).items()}
_rmse_curve_max_step = max(rmse_curve_p2)  # self-adjusting - was hardcoded to 56, which would
                                            # have silently KeyError'd once the horizon was
                                            # truncated to 32 steps
def rmse_at_p2(step):
    lo = max(1, min(_rmse_curve_max_step, int(round(step))))
    return rmse_curve_p2[lo]

# Personal 2.0's OWN chart band - severity-conditioned, NOT the static rmse_at_p2 curve above
# (that curve stays in use only as NWS's fallback band when HEFS can't be parsed - a different,
# unrelated use). rmse_at_p2 blends calm and storm days into one historical average per lead time,
# which can't narrow during a confirmed-calm/ordinary regime - confirmed too wide at short lead
# (k=1, 6h out: 1.63in static vs 0.18in real average-case error) after a user caught the live chart
# looking suspiciously wide right when conditions were calm. `severity` is the exact same ordinary-
# vs-storm regime disagreement personal2_forecast() already computes to pick its blend weight (see
# that function) - refit here as a direct predictor of |error|, across the FULL k=1..32 range the
# chart actually needs (build_error_predictor_v3.py; build_error_predictor_v2.py's own version was
# only fit/valid at k=16/32 and extrapolated backwards at short lead - checked directly). Validated
# out-of-sample on both a genuine holdout year and 2026 itself (MAE 0.76/0.85/0.89in on
# train/2022/2026 respectively - see AGENTS.md).
P2_BAND_A, P2_BAND_B, P2_BAND_C = 0.155, 1.883, 0.0452  # inches; |error| = A + B*severity + C*k
P2_BAND_FLOOR_IN = 0.05  # same non-negative-only floor convention as the NWS HEFS band above -
                         # real near-term error genuinely can be tiny, don't inflate it

def p2_band_ft(k, severity):
    return max(P2_BAND_FLOOR_IN, P2_BAND_A + P2_BAND_B * severity + P2_BAND_C * k) / 12.0

print('Fetching current conditions...')
last_harney = ds.latest_harney()
last_monroe = ds.latest_monroe()

# Jesup's own SJRWMD gauge can go offline for hours (confirmed live) - jesup_with_fallback()
# estimates through any such gap using the Harney+Monroe translation formula, bias-corrected
# against the last real reading (see data_store.py: same module now, also home to the outlier
# rejection that fixed a separate live incident - a false ~10 ft spike right as the gauge came back
# online). Using the fallback-corrected value here (not just in the display charts) matters more
# than it might look: `bias` below feeds the ENTIRE NWS-based and Personal 2.0 forecast
# trajectories, so a stale/bad last_jesup would silently bias every downstream number, not just
# one displayed dot.
_jesup_triples = ds.jesup_with_fallback()
_last_jesup_dt, last_jesup, jesup_is_estimated = _jesup_triples[-1]
last_jesup_time = _last_jesup_dt.astimezone()  # local (Eastern) aware, matching latest_jesup_level()'s
                                                 # own convention - email_social_card.py's
                                                 # _fmt_last_jesup_time assumes this representation
if jesup_is_estimated:
    print(f'  Jesup gauge appears offline - using a Harney+Monroe-formula estimate for the current reading')
bias = last_jesup - p.predict(last_harney, last_monroe)
now = datetime.datetime.now(datetime.timezone.utc)
print(f'  Harney {last_harney:.2f} ft NAVD88, Monroe {last_monroe:.2f} ft NAVD88, Jesup {last_jesup:.2f} ft NAVD88, bias {bias:+.3f} ft')

print('Fetching NWS forecast trajectory...')
harney_fc, issued_h = _retry(lambda: p.nws_forecast('GENF1', navd88_offset=p.HARNEY_NAVD88_OFFSET))
monroe_fc, issued_m = _retry(lambda: p.nws_forecast('SNFF1', navd88_offset=p.MONROE_NAVD88_OFFSET))
times = sorted(set(harney_fc) & set(monroe_fc))

# Real NWS forecast uncertainty only exists as the HEFS probabilistic chart image (no numeric
# API - see hefs_parse.py's docstring). Try to read it; fall back to the old borrowed-curve
# approach (and say so, not silently) if anything about the chart doesn't match expectations.
print('Fetching HEFS probabilistic charts for real NWS uncertainty...')
hefs_note = None
harney_hefs = monroe_hefs = None
try:
    # data_store.hefs_points() caches the PNG on disk per exact issuance - this used to be an
    # independent download from build_correction_charts.py's own HEFS fetch for the SAME issuance,
    # up to 3x per cycle for the identical chart; now whichever of the two scripts runs first
    # fetches it, the other reads the cached bytes.
    harney_hefs = ds.hefs_points('GENF1', issued_h)
    monroe_hefs = ds.hefs_points('SNFF1', issued_m)
    # The HEFS chart's own real generation time isn't necessarily issued_h_dt/issued_m_dt (those
    # are the DETERMINISTIC forecast's issuance - the HEFS ensemble runs on its own, less frequent
    # schedule) - _calibrate_x has no way to catch a mismatch there on its own, since it just
    # trusts whatever issued_time it's given (see check_matches_reality's docstring). Sanity-check
    # against the live reading (NAVD88 - same as the chart; see hefs_parse.py's module docstring
    # for how that was confirmed - a previous wrong "native" assumption here made this check fail
    # on essentially every real chart, needlessly falling back to the model-based curve below)
    # before trusting the band.
    hefs_parse.check_matches_reality(harney_hefs, now, last_harney)
    hefs_parse.check_matches_reality(monroe_hefs, now, last_monroe)
    print('  HEFS charts parsed OK - using real NWS ensemble uncertainty')
except hefs_parse.ParseError as e:
    hefs_note = str(e)
    print(f'  HEFS parse failed ({e}) - falling back to model-based uncertainty curve for NWS points')

points = []
# anchor: current observed point, day 0
points.append({
    'date': now.isoformat(), 'days_ahead': 0.0, 'median': round(last_jesup, 3),
    'harney': round(last_harney, 2), 'monroe': round(last_monroe, 2), 'source': 'observed',
    'estimated': jesup_is_estimated,
})
nws_hefs_points_used = 0
for t in times:
    h, m = harney_fc[t], monroe_fc[t]
    central = p.predict(h, m) + bias
    tdt = datetime.datetime.fromisoformat(t.replace('Z', '+00:00'))
    days_ahead = (tdt - now).total_seconds() / 86400.0
    if days_ahead <= 0:
        continue
    row = {'date': t, 'days_ahead': round(days_ahead, 3), 'median': round(central, 3),
           'harney': round(h, 2), 'monroe': round(m, 2), 'source': 'nws', 'nws_sigma_source': 'model'}
    band_lo = band_hi = None
    if harney_hefs is not None and monroe_hefs is not None:
        try:
            # hefs_parse's values are already NAVD88 (confirmed - see its module docstring), no
            # offset conversion needed before predict().
            h_lo, h_med, h_hi = hefs_parse.interp_hefs(harney_hefs, tdt)
            m_lo, m_med, m_hi = hefs_parse.interp_hefs(monroe_hefs, tdt)
            j_lo_hefs = p.predict(h_lo, m_lo) + bias
            j_med_hefs = p.predict(h_med, m_med) + bias
            j_hi_hefs = p.predict(h_hi, m_hi) + bias
            # Real HEFS uncertainty is applied around OUR OWN central estimate (the deterministic
            # forecast's, same as the rest of this project), not HEFS's own median - the two
            # medians diverge smoothly at longer lead times (see AGENTS.md); what's wanted here is
            # the forecast's width, not a second central estimate. Asymmetric by construction
            # (HEFS bands are genuinely asymmetric, tighter below than above during a recession -
            # see AGENTS.md) - combined in quadrature with the Harney/Monroe->Jesup translation
            # error on each side independently.
            # No floor beyond non-negative: HEFS's real near-term spread genuinely IS tiny and
            # asymmetric (confirmed directly, check_hefs_median_position.py) - an earlier 0.01ft
            # floor here was inflating whichever side's real gap was smaller than that, diluting
            # real skew into a falsely near-symmetric band (the user caught this: "the line is
            # dead center... that's not what NWS shows" - NWS's own HEFS ensemble median sits
            # much closer to one edge than the other, especially at longer lead times).
            sigma_hefs_lo = max(0.0, (j_med_hefs - j_lo_hefs) / 1.645)
            sigma_hefs_hi = max(0.0, (j_hi_hefs - j_med_hefs) / 1.645)
            sigma_translation = translation_rmse(days_ahead)
            band_lo = (sigma_hefs_lo ** 2 + sigma_translation ** 2) ** 0.5
            band_hi = (sigma_hefs_hi ** 2 + sigma_translation ** 2) ** 0.5
            row['nws_sigma_source'] = 'hefs'
            nws_hefs_points_used += 1
        except hefs_parse.ParseError:
            pass  # this forecast time falls outside the HEFS chart's own 10-day range
    if band_lo is None:
        # Fallback: Personal 2.0's own empirical error curve (the only in-house lead-time-
        # dependent error curve now that Personal 1.0 is out of the chart), symmetric.
        band_lo = band_hi = rmse_at_p2(days_ahead * 4)
    for name, z in Z.items():
        band = band_hi if z >= 0 else band_lo
        row[name] = round(central + z * band, 3)
    points.append(row)

print(f'  {nws_hefs_points_used}/{len(times)} NWS forecast points used real HEFS uncertainty'
      + (f' (fell back for the rest: {hefs_note})' if nws_hefs_points_used < len(times) else ''))

# Smooth the NWS central line: NWS's own deterministic API publishes Harney and Monroe each
# rounded to the nearest 0.1 ft. Each series is individually smooth/monotonic, but their 0.1ft
# rounding steps land in different 6-hour slots, so predict()'s weighted combination saws up and
# down as each input ticks independently - a real artifact of combining two coarsely-quantized
# sources, confirmed directly (check_bumpiness_detail.py: Monroe ticking up contributes a visible
# +0.076ft step, Harney ticking down a -0.032ft step, alternating). Neither NWS's own hydrograph
# nor the HEFS chart show this, since neither recombines two independently-rounded series through
# a sensitive formula - a light centered moving average removes the quantization noise while
# preserving the real trend and the (unchanged) uncertainty band shape around each smoothed point.
nws_pts = [pt for pt in points if pt['source'] == 'nws']
if len(nws_pts) >= 3:
    old_medians = [pt['median'] for pt in nws_pts]
    for i, pt in enumerate(nws_pts):
        if i == 0:
            new_median = (old_medians[0] + old_medians[1]) / 2
        elif i == len(nws_pts) - 1:
            new_median = (old_medians[-2] + old_medians[-1]) / 2
        else:
            new_median = (old_medians[i - 1] + 2 * old_medians[i] + old_medians[i + 1]) / 4
        delta = new_median - old_medians[i]
        pt['median'] = round(new_median, 3)
        for name in Z:
            if name in pt:
                pt[name] = round(pt[name] + delta, 3)

nws_max_days = max(pt['days_ahead'] for pt in points if pt['source'] == 'nws')
print(f'  NWS trajectory covers out to {nws_max_days:.1f} days')

print('Running Personal 2.0 (6-hourly) cross-check trajectory - also completes the chart past NWS\'s horizon...')
p2_traj, p2_today = p2.personal2_forecast(bias=bias)

p2_today_dt = p2_today.replace(tzinfo=datetime.timezone.utc)
p2_today_days_ahead = (p2_today_dt - now).total_seconds() / 86400.0
print(f"  Personal 2.0's own reference bin: {p2_today} ({p2_today_days_ahead:+.2f} days from now)")

# Personal 2.0's own day-0 anchor: ITS OWN last known actual conditions (real Harney/Monroe
# 6-hour means for its own reference bin, run through the same translation+bias), not the live
# instantaneous reading - so its chart starts from what it actually knew.
harney_at_p2_today = _retry(lambda: p2.fetch_usgs_iv_6h('02234000', '00065', days=3)).get(p2_today)
monroe_at_p2_today = _retry(lambda: p2.fetch_usgs_iv_6h('02234500', '00065', days=3)).get(p2_today)
if harney_at_p2_today is not None:
    harney_at_p2_today -= p.HARNEY_NAVD88_OFFSET
if monroe_at_p2_today is not None:
    monroe_at_p2_today -= p.MONROE_NAVD88_OFFSET
p2_anchor_jesup = (p.predict(harney_at_p2_today, monroe_at_p2_today) + bias
                   if harney_at_p2_today is not None and monroe_at_p2_today is not None else last_jesup)

points_p2_full = [{
    'date': p2_today_dt.isoformat(), 'days_ahead': round(p2_today_days_ahead, 3),
    'median': round(p2_anchor_jesup, 3),
    'harney': round(harney_at_p2_today, 2) if harney_at_p2_today is not None else None,
    'monroe': round(monroe_at_p2_today, 2) if monroe_at_p2_today is not None else None,
    'source': 'observed',
}]
for k, h_k, m_k, j_k, severity in p2_traj:
    target_dt = (p2_today_dt + k * p2.STEP)
    days_ahead = (target_dt - now).total_seconds() / 86400.0
    band = p2_band_ft(k, severity)
    row = {'date': target_dt.isoformat(), 'days_ahead': round(days_ahead, 3), 'median': round(j_k, 3),
           'harney': round(h_k, 2), 'monroe': round(m_k, 2), 'source': 'personal2', 'severity': round(severity, 3)}
    for name, z in Z.items():
        row[name] = round(j_k + z * band, 3)
    points_p2_full.append(row)
    if days_ahead > nws_max_days:
        points.append(dict(row))  # also extend the combined/compare chart past NWS's horizon

points.sort(key=lambda r: r['days_ahead'])
out = {
    'generated_at': now.isoformat(),
    'last_jesup': round(last_jesup, 2),
    'last_jesup_time': str(last_jesup_time),
    'jesup_is_estimated': jesup_is_estimated,
    'last_harney': round(last_harney, 2),
    'last_monroe': round(last_monroe, 2),
    'bias': round(bias, 3),
    'nws_issued_harney': issued_h,
    'nws_issued_monroe': issued_m,
    'nws_max_days': round(nws_max_days, 1),
    'nws_hefs_points_used': nws_hefs_points_used,
    'nws_hefs_points_total': len(times),
    'nws_hefs_fallback_note': hefs_note,
    'points': points,
    'points_p2_full': points_p2_full,
    'storm_peaks': STORM_PEAKS,
}
json.dump(out, open(os.path.join(DASHBOARD_DIR, 'fan_chart_data.json'), 'w'), indent=1)
print('wrote fan_chart_data.json,', len(points), 'points')
peak = max(points, key=lambda r: r['median'])
print(f"peak median: {peak['median']:.2f} ft at {peak['days_ahead']:.1f} days ahead ({peak['source']})")
