"""
Personal 2.0: a 6-hourly companion to Personal 1.0 (predict_jesup_crest.py's
--rainfall-forecast path). Originally built to cover the same ~14-day horizon Personal 1.0 does,
in 56 steps of 6 hours each instead of 14 daily steps - built because Personal 1.0's daily
resolution can't describe *when within a day* things change (see AGENTS.md and the project's
time-axis bugfix history). HORIZON NOW TRUNCATED TO 8 DAYS (32 steps) - see the two UPDATE blocks
near the end of this docstring for why; read those before trusting any "14 days" or "9-day"
language elsewhere in this docstring, which describes the model's history, not its current shape.

Validated via leave-one-event-out backtesting against the 5 historical storms sub-daily USGS
data can reach (2008+: Fay, Irma, Ian, Nicole, Milton - the Sept 2002 system predates the iv
archive) plus a held-out-2022 general-accuracy check (see backtest_personal2.py).

Result, honestly: genuinely better GENERAL accuracy (0.347 ft RMSE vs Personal 1.0's 0.396 ft
at the same 9-day lead, growing to ~12% better at 14 days) and now close to parity at storm
crests (mean|miss| 0.509 ft vs 0.489 ft) after adding a rain-BURST-magnitude feature (see
featset()'s comment and search_rain_bursts.py / burst_feature_test.py): searching all ~27,000
ordinary 6-hourly periods in the record (not just named storms) found that the single largest
24-hour rainfall burst within the forecast window correlates with forecast error even more
strongly (r=0.44) than the total future rain already used as a feature (r=0.41) - while a pure
concentration ratio (burst/total) does not (r=0.03). Adding burst magnitude as its own feature
cut Milton's miss from 1.66 to 1.42 ft and improved general RMSE at every lead time tested.
Nicole's miss is essentially unchanged - its specific failure mode (a burst arriving in the very
last day and a half of the window, which the basin hadn't had time to respond to yet) isn't
something a same-window burst feature can anticipate; that would need a different fix. Treat this
as a genuine second opinion, not a strict upgrade over Personal 1.0 - the two can still disagree,
and that disagreement is itself informative.

UPDATE - weighted least squares (fit_ols now takes per-sample weights, default in backtest_
personal2.py): a delta-grading analysis ("How Much, How Wrong") found predicted CHANGE in level
undershoots the real change by ~31% at the median - classic OLS attenuation, since ~27,000
ordinary-day samples swamp the few hundred storm-scale ones in an unweighted fit. A multiplicative
post-hoc "fudge factor" correction was tested and rejected (helped the aggregate metric but made
storm-window accuracy *worse* on robust testing, 0.256->0.316 ft mean|miss| across all 337
forecasts in the 5 storms' full windows - see AGENTS.md). Weighting each training sample by the
magnitude of its own real change (magnitude_weight() in backtest_personal2.py) fixes this at the
source instead: general 2022 RMSE improved 0.347->0.305 ft, AND the same full-window storm test
improved too, 0.256->0.231 ft (Milton 0.319->0.185, Ian 0.434->0.317; Fay/Irma/Nicole each got
mildly worse, but the net across all 337 forecasts is a real win, not a wash). Current baked
9-day numbers: 0.305 ft general RMSE, single-point-per-storm mean|miss| 0.500 ft (Fay -0.65, Irma
+0.25, Ian +0.23, Nicole -0.92, Milton +0.45).

UPDATE - day-5 chart "bump" fixed, and it was a real leakage bug, not just cosmetic. A user
noticed a sharp bump/dip in the published chart right around day 5. Root cause (see
backtest_personal2.py's long comment on surge_lagged_feature): for forecast horizons beyond
SURGE_LAG_STEPS (20 steps = 5 days), the surge sub-model's "lagged" feature looked up a Mayport
surge reading from *between* the issue time and the target time - unknowable at real forecast
time. Backtesting (full hindsight) let this silently work, amounting to leakage into every k > 20
fit; live production simply never has that data (confirmed empirically - the surge fetch never
extends past "now"), and the number of still-available points in the smoothing window shrank
unpredictably as more of it crossed into the future, which is what was actually swinging the
surge coefficients and producing the bump - not the hard on/off switch originally blamed. Fixed
by clamping the lookup so it never looks past (issue_time + a small fixed offset), with that
offset chosen so the clamp's own transition lands exactly where the feature's blend-in weight is
still zero - no discontinuity contributes anything to the output. Honest cost: general RMSE
0.305 -> 0.316 ft, full-window storm mean|miss| 0.231 -> 0.242 ft (the old numbers were partly
inflated by the leakage). Current baked 9-day numbers: 0.316 ft general RMSE.

UPDATE - discharge feature tested and REJECTED. A user hypothesized that stream discharge (cfs)
at each site's own gauge should be a faster leading indicator than stage height, since a flat,
lake-dominated system's level lags behind flow. Tested as current discharge + discharge trend,
then (after raw discharge destabilized the fit - collinear with level via the rating curve) as
trend alone, at every lead time from 1 to 9 days (discharge_multi_k_test.py). No meaningful
signal at any lead time tested, and measurably worse at 9 days on the full-window storm test.
Not deployed - see AGENTS.md for the full writeup, including why this makes sense (level and
discharge trends are redundant, not orthogonal, if they're linked by a roughly fixed rating
curve).

UPDATE - rain-forecast leakage found and fixed (same class of bug as the surge leakage above,
but bigger, since rain is the dominant feature). future_sum/future_max24h pulled from the SAME
historical rain series used for trailing sums, with no distinction between "known" and
"would-be-forecast" - so during backtesting (full hindsight), the "future rain" features saw the
REAL rain that fell during the ENTIRE k-step window, for every k up to 56 (14 days). Live
production only ever has a real NOAA QPF forecast out to ~31 steps (7.75 days, confirmed
empirically) and assumes zero further rain beyond that - so backtesting was scoring against
information no real forecast at lead times beyond ~8 days could ever have. Quantified
(rain_leakage_test.py): RMSE at 9 days barely moved (0.316 -> 0.333 ft) but at 14 days it was
0.420 -> 0.685 ft - a 63% understatement of the true error at the far end of the old horizon.
Fixed by capping every future-rain lookup at QPF_HORIZON_STEPS, in training as well as
prediction (see backtest_personal2.py's longer comment).

UPDATE - forecast horizon truncated from 14 to 8 days, a user's call backed by the corrected
per-horizon RMSE curve. Day-over-day RMSE growth has a local MINIMUM right at day 7->8 (+0.022,
the smoothest point on the whole curve) before nearly doubling at 8->9 (+0.042) and accelerating
further every day after (+0.075/day by day 10-11) - that minimum lands exactly at the edge of
the real ~7.75-day QPF horizon above, which is the actual mechanistic reason, not a coincidence.
*An earlier draft of this reasoning suggested 9 days instead of 8 - that was anchored on this
project's longstanding "9-day" reporting habit (Personal 1.0's own convention), not on what the
curve actually does; the data points to 8, and 8 is what shipped.* Beyond 8 days the model is
still meaningfully better than naive persistence/trend-extrapolation baselines
(persistence_baseline_test.py: at 14 days, model 0.685 ft vs persistence 1.245 ft vs trend
2.216 ft) - not noise - but the absolute uncertainty band (~+/-1.1 ft at 90% by day 14) is too
wide to be decision-useful for this tool's core purpose, so the horizon now stops where real
rain information does rather than extrapolating for another 6 days on persistence and hope.
MAX_HORIZON_STEPS is now 32 (8 days), and K in backtest_personal2.py (the standard reporting
lead time used throughout its backtest/validation code) is now 32, not 36.

UPDATE - regime-switching hybrid deployed (a user's idea, closer to how NWS's own ensemble
guidance works - different behavior for different situations, not one fixed compromise).
A user noticed Personal 2.0 had drifted further from NWS's own forecast since weighted least
squares was deployed. Testing weighted vs unweighted across 7 different holdout years (not just
2022, which happens to contain 2 of the 5 named storms) found weighted LS wins clearly in every
storm year (2017/2022/2024: +3% to +14%) and LOSES in quiet years (2010: -13%, 2021: -15%) - a
genuine bias-variance tradeoff, not a universal improvement. Built a regime detector
(is_storm_regime() in backtest_personal2.py) using only signals available in a real forecast -
current trend, trailing rain, current surge, no future data - calibrated against the 5 known
storms' own precursor conditions. One important correction during calibration: a future-rain-only
detector completely missed Ian (its driving rain had already fallen upstream and was propagating
down the chain, not still ahead of the forecast window - future burst/total were both exactly
0.0 for Ian), which is why this detector leans on trend/trailing signals instead. Validated across
the same 7 holdout years: the hybrid lands within ~1% of (or beats) the better single-mode choice
in 6 of 7 years, actually beating pure weighted LS in 2022 and 2024 by picking the right tool for
specific issue times within those years rather than one fixed setting for the whole year. The one
weak spot is Irma, where the hybrid underperforms pure weighted LS by ~10% - her own precursor
signal was borderline on every input tested, likely causing the regime to flicker across her
forecast window rather than staying consistently in "storm" mode. Current baked 8-day numbers:
general RMSE 0.274 ft (vs 0.291 ft pure-weighted - an improvement), full-window storm mean|miss|
0.242 ft (vs 0.231 ft pure-weighted - a small regression, driven by Ian/Milton/Irma; Nicole
improves substantially). `baked_personal2_coefficients.py` now stores two full coefficient sets
(_STORM / _ORDINARY suffixes); `personal2_forecast()` computes the regime once per issue time and
uses that one set for the whole trajectory, rather than switching per lead-time step.

UPDATE - LATE-WINDOW RAIN feature added, directly targeting Nicole's long-standing documented
miss ("Nicole's miss is essentially unchanged - its specific failure mode (a burst arriving in
the very last day and a half of the window, which the basin hadn't had time to respond to yet)
isn't something a same-window burst feature can anticipate" - see the burst-feature UPDATE above).
burst_b/burst_l find the single worst 24h window ANYWHERE in the k-step horizon; they can't tell
an early burst (basin has days left to respond) from a late one (no response time left before the
target time - Nicole's exact case). New feature: total rain specifically within the LAST
LATE_WINDOW_STEPS of the forecast window, separate from total-anywhere and burst-anywhere.
Window length swept at 4/6/8/12/16 steps (1/1.5/2/3/4 days) via leave-one-event-out backtest
(personal2_experiments.py) against the REAL architecture (previous attempts at a long-horizon fix
- a free-refit translation, a frozen-head-difference one-shot model, naive recursive day-stepping,
an additive correction on top of a routed-Monroe feature - were all tested against a simplified
reconstruction missing Wekiva/surge/burst, and every one of them specifically broke Ian; testing
directly against this real file instead was the fix). 4 steps (1 day) won clearly. Numbers below
are the REGIME-HYBRID ones (what this function actually runs live) - found, while diagnosing Fay
just below, that backtest_personal2.py's own __main__ had never actually exercised the regime
hybrid before now (always validated pure-weighted fitting instead); the true live-equivalent
numbers are slightly BETTER than the pure-weighted ones first measured. 8-day mean|miss|
0.242 -> 0.210 ft (Nicole -0.83 -> -0.15, an 82% cut; Milton +0.40 -> +0.26; Irma +0.26 -> +0.23;
Fay essentially unchanged at -0.41, see below; Ian +0.01 -> +0.00), AND general 2022 RMSE
improved too (0.274 -> 0.268 ft) despite the feature being chosen for storm-crest accuracy, not
general RMSE. Separately tested and REJECTED in the same pass: adding routed Harney (current
value + trend) as an extra feature to Monroe's OWN forecast - this is the third independent test
harness (after two simplified reconstructions earlier this session) where it specifically hurt
Ian (+0.01 -> -0.31 ft) even though it modestly helped general RMSE; retired for good.

Fay is now the single worst remaining miss (-0.41 ft). Diagnosed directly
(diagnose_fay_miss.py): her issue time IS flagged storm regime, but the WEIGHTED Harney fit
overshoots badly for her specifically (12.29 ft predicted vs ~10.95 actual - she's a slow,
8-day-long soaker that barely moves Harney at all, not a sharp riser) while the UNWEIGHTED fit
nearly nails it (11.71 vs the same ~10.95, close enough that Monroe's accurate prediction carries
Jesup to a -0.02 ft miss instead of -0.41). Tested forcing Harney alone to always use unweighted
coefficients regardless of regime (test_harney_always_unweighted.py) - fixes Fay (-0.41 -> -0.22)
but breaks Milton worse (+0.26 -> +0.63, Milton genuinely needs weighted Harney), net mean|miss|
0.210 -> 0.253. Rejected: an accepted cost of a binary (not continuous) regime switch, not a new
bug - Fay is simply the one case where the detector's storm/ordinary call doesn't suit the storm
it fired on. A continuous blend weight (rather than an on/off switch) is the natural next idea if
this is revisited - tried next (see below), works well, not yet integrated.

UPDATE - major backtest/live measurement gap found and fixed: backtest_personal2.py's own
validation had NEVER applied the live bias anchor (`bias = actual_jesup_now - jesup_translate(
harney_now, monroe_now)`, added to every k-ahead prediction in personal2_forecast()) at any K,
in this project's history. The raw translate formula carries a persistent +1.06 in same-day bias
across all 18 years of data (baked into its fixed coefficients, not a forecast artifact) that
the live anchor was always correcting for and the backtest wasn't - discovered while measuring
the user's actual 1-day accuracy target for the first time (see below) and finding the "normal
day" error was almost entirely a constant bias, not noise. Every absolute number quoted above and
throughout this project's history from this harness was measuring something other than true live
behavior; corrected numbers: 8-day regime-hybrid mean|miss| 0.210 -> 0.250 ft (Fay -0.32, Irma
+0.26, Ian -0.33, Nicole -0.21, Milton +0.13 - Fay/Milton improve, Ian regresses: the anchor is a
point-in-time snapshot that can go stale either direction over a full 8 days, an inherent
property of the already-deployed design, not a new bug), general RMSE 0.268 -> 0.274 ft. The
late-window-rain feature's RELATIVE benefit is unaffected (the bias is a constant added equally
regardless of which downstream feature produced h/m) - only the absolute baseline this project
has quoted is revised. See AGENTS.md's "Found and fixed: the live bias-anchor..." section for
full detail, including the corrected 1-day (K=4) numbers below.

UPDATE - the user's accuracy targets (3 in max error during rapid rise, 0.25 in average
otherwise) are for the 1-DAY horizon specifically, not 8 days - this had never been measured
before (every prior backtest reported one 8-day number). With the bias-anchor fix above applied:
NORMAL-day mean error at K=4 is 0.37 in (down from an uncorrected 1.07 in - most of the original
gap to the 0.25 in target was the missing bias anchor, not a real model deficiency). RAPID-RISE
max error is 16.9 in, driven almost entirely by Hurricane Ian's literal onset (2022-09-28 00:00
UTC: future 1-day local rain = 6.52 in, ~99.7th+ percentile of the whole 2008-2026 record, hitting
while Harney/Monroe were still completely flat). Excluding that one event's 8 correlated samples,
the worst remaining 1-day rapid-rise case drops to 6.6 in, and the median of all 66 rapid-rise
samples in the 2022 test year is already 2.5 in - under the 3 in target. A hinge term on extreme
future rain gave only marginal help on the Ian-onset case specifically (test_quad_rain_1day.py) -
this looks like a genuine out-of-training-distribution extrapolation limit (a near-unprecedented
rain total arriving on an unusually flat baseline), not something more feature engineering on the
same linear-regression paradigm closes easily.

Known simplification: Wekiva-basin rainfall reuses the Sanford (SFB) ASOS station as a proxy
(no clean ASOS-equivalent station sits at the Wekiva coordinate Personal 1.0's MRMS source used).

Usage: python predict_jesup_personal2.py
"""
import json, datetime, os, urllib.request, urllib.error, re, time
import concurrent.futures
import predict_jesup_crest as p1  # reuse BETA0/.../predict() - the translation must never drift
import fetch_asos_6h
import data_store as ds

from baked_personal2_coefficients import (
    WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM,
    WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY,
)

STEP = datetime.timedelta(hours=6)
MAX_HORIZON_STEPS = 32  # 8 days - truncated from 14 (56 steps); see module docstring

# Same path build_storm_overlay_charts.py's own read side loads from (see that file's
# archived_p2_trajectory()) - duplicated, not imported, per this project's
# small-independent-copy convention.
P2_TRAJECTORY_ARCHIVE_PATH = os.path.join(ds.FORECAST_DIR, 'p2_trajectory_archive.json')
P2_TRAJECTORY_ARCHIVE_RETENTION_DAYS = 60
SURGE_LAG_STEPS = 20
TREND_LOOKBACK_STEPS = 4
TRAILING_STEPS = 56
# Explicit cap matching backtest_personal2.py's QPF_HORIZON_STEPS - was relying implicitly on the
# live QPF fetch simply running out of data past ~31 steps, which happened to give the same
# result but was fragile (NOAA could someday extend/shrink its grid horizon). Capping explicitly
# keeps training and live prediction provably consistent rather than accidentally consistent.
QPF_HORIZON_STEPS = 31

UPPER_BASIN_STATIONS = p1.UPPER_BASIN_STATIONS
UPPER_BASIN_COORDS = p1.UPPER_BASIN_COORDS
LOCAL_STATION = p1.LOCAL_STATION
LOCAL_COORDS = p1.LOCAL_COORDS
WEKIVA_RAIN_COORDS = p1.WEKIVA_RAIN_COORDS  # kept for reference; not used live (SFB proxy instead)


# ---------------------------------------------------------------------------
# Live fetch functions - trailing window only, mirroring predict_jesup_crest.py's production
# path (fetch what's needed for TRAILING_STEPS of history + live conditions, not full history)
# ---------------------------------------------------------------------------
def fetch_usgs_iv_6h(site, parm, days=20):
    """Uses the JSON (WaterML) output, not the legacy RDB format, specifically for its
    timestamps: RDB gives local time + a separate tz_cd column ('EST'/'EDT') that an earlier
    version of this fetch ignored, silently mixing local-time-keyed river data with UTC-keyed
    surge/rain data - up to a 5-hour misalignment against a 6-hour bin width. JSON's dateTime
    field embeds the UTC offset directly, parseable unambiguously with no lookup table. Cached via
    data_store (fetch-the-gap-only)."""
    def _raw(start_dt):
        start = start_dt.date().isoformat()
        url = f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd={parm}&startDT={start}&format=json'
        data = json.loads(p1.fetch(url, timeout=60))
        readings = {}
        for ts in data.get('value', {}).get('timeSeries', []):
            for row in ts.get('values', [{}])[0].get('value', []):
                v = row.get('value')
                if v in (None, '', 'Ice', 'Eqp'): continue
                try:
                    dt_local = datetime.datetime.fromisoformat(row['dateTime'])
                    dt = dt_local.astimezone(datetime.timezone.utc).replace(tzinfo=None)
                    val = float(v)
                except (ValueError, KeyError):
                    continue
                readings[dt] = val
        bins = {}
        for dt, v in readings.items():
            bin6 = dt.replace(hour=(dt.hour // 6) * 6, minute=0, second=0, microsecond=0)
            bins.setdefault(bin6, []).append(v)
        return {dt: sum(vs) / len(vs) for dt, vs in bins.items()}
    start = datetime.datetime.now() - datetime.timedelta(days=days)
    return ds.cached_datetime_dict(f'usgs_iv_6h_{site}_{parm}', _raw, start)


def fetch_surge_recent_6h(days=15):
    """Preliminary 6-min water_level (not the verified hourly_height product, which lags ~3
    weeks - same reasoning as predict_jesup_crest.py's fetch_mayport_surge_recent). Cached via
    data_store (fetch-the-gap-only)."""
    def _raw(start_dt):
        end = datetime.date.today()
        start = start_dt.date()
        base = 'https://api.tidesandcurrents.noaa.gov/api/prod/datagetter'
        params_obs = (f'station={p1.MAYPORT_SURGE_STATION}&product=water_level&datum=MLLW&time_zone=gmt'
                      f'&units=english&format=json&begin_date={start:%Y%m%d}&end_date={end:%Y%m%d}')
        params_pred = (f'station={p1.MAYPORT_SURGE_STATION}&product=predictions&datum=MLLW&time_zone=gmt'
                       f'&units=english&format=json&begin_date={start:%Y%m%d}&end_date={end:%Y%m%d}&interval=h')
        obs = json.loads(p1.fetch(f'{base}?{params_obs}', timeout=30)).get('data', [])
        pred = json.loads(p1.fetch(f'{base}?{params_pred}', timeout=30)).get('predictions', [])
        obs_by_hr, pred_by_hr = {}, {}
        for row in obs:
            v = row.get('v')
            if v not in (None, ''):
                dt = datetime.datetime.strptime(row['t'], '%Y-%m-%d %H:%M')
                obs_by_hr.setdefault(dt.replace(minute=0), []).append(float(v))
        for row in pred:
            v = row.get('v')
            if v not in (None, ''):
                dt = datetime.datetime.strptime(row['t'], '%Y-%m-%d %H:%M')
                pred_by_hr[dt] = float(v)
        hourly_surge = {dt: (sum(vs) / len(vs)) - pred_by_hr[dt] for dt, vs in obs_by_hr.items() if dt in pred_by_hr}
        bins = {}
        for dt, v in hourly_surge.items():
            bin6 = dt.replace(hour=(dt.hour // 6) * 6)
            bins.setdefault(bin6, []).append(v)
        return {dt: sum(vs) / len(vs) for dt, vs in bins.items()}
    start = datetime.datetime.now() - datetime.timedelta(days=days)
    return ds.cached_datetime_dict('surge_recent_6h', _raw, start)


def fetch_rain_recent_6h(station, days=20):
    """Live trailing ASOS rain, deduped to 6-hour bins - see fetch_asos_6h.py (Phase 0's
    verified-against-Milton dedup logic: max p01i per calendar hour, summed into 6h bins). Cached
    via data_store (fetch-the-gap-only)."""
    def _raw(start_dt):
        return fetch_asos_6h.fetch_station_6h_rain(station, start_dt.date(), datetime.date.today())
    start = datetime.datetime.now() - datetime.timedelta(days=days)
    return ds.cached_datetime_dict(f'rain_recent_6h_{station}', _raw, start)


def _area_weighted_mean_6h(per_station):
    out = {}
    for dt in set().union(*per_station.values()):
        wsum, vsum = 0.0, 0.0
        for name, series in per_station.items():
            if dt in series:
                w = UPPER_BASIN_STATIONS[name]
                wsum += w
                vsum += w * series[dt]
        if wsum > 0:
            out[dt] = vsum / wsum
    return out


def fetch_rain_forecast_6h(lat, lon):
    """NOAA's gridded QPF forecast, binned to 6-hour sums (daily in Personal 1.0's version)."""
    req = urllib.request.Request(f'https://api.weather.gov/points/{lat},{lon}',
                                  headers={'User-Agent': 'jesup-crest-model (research use)'})
    points = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
    grid_url = points['properties']['forecastGridData']
    req2 = urllib.request.Request(grid_url, headers={'User-Agent': 'jesup-crest-model (research use)'})
    grid = json.loads(urllib.request.urlopen(req2, timeout=20).read().decode())
    qpf = grid['properties']['quantitativePrecipitation']['values']
    bins = {}
    for v in qpf:
        start_str, dur = v['validTime'].split('/')
        start = datetime.datetime.fromisoformat(start_str).replace(tzinfo=None)
        m = re.match(r'PT(\d+)H', dur)
        hours = int(m.group(1)) if m else 1
        val = (v['value'] or 0) / 25.4  # mm -> in
        for h in range(hours):
            t = start + datetime.timedelta(hours=h) - datetime.timedelta(hours=5)  # approx EST
            bin6 = t.replace(hour=(t.hour // 6) * 6, minute=0, second=0, microsecond=0)
            bins[bin6] = bins.get(bin6, 0.0) + val / hours
    return bins


def fetch_basin_forecast_6h():
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(UPPER_BASIN_STATIONS)) as ex:
        futures = {name: ex.submit(_retry, lambda name=name: fetch_rain_forecast_6h(*UPPER_BASIN_COORDS[name]))
                   for name in UPPER_BASIN_STATIONS}
        per_station = {name: f.result() for name, f in futures.items()}
    return _area_weighted_mean_6h(per_station)


# ---------------------------------------------------------------------------
# Staged-model machinery (identical to backtest_personal2.py - see that file's comments for
# the full rationale behind each piece, including the trend-smoothing fix)
# ---------------------------------------------------------------------------
def trailing_sum(series, dt, steps=TRAILING_STEPS):
    total, any_data = 0.0, False
    for i in range(steps):
        v = series.get(dt - i * STEP)
        if v is not None: total += v; any_data = True
    return total if any_data else None

def future_sum(series, dt, k):
    total, any_data = 0.0, False
    for i in range(1, k + 1):
        v = series.get(dt + i * STEP)
        if v is not None: total += v; any_data = True
    return total if any_data else 0.0  # beyond the QPF's own horizon, assume no more rain

def future_max24h(series, dt, k):
    """Largest 24-hour (4 consecutive 6h bins) rainfall total within the next k steps - see
    backtest_personal2.py's featset comment for the full rationale (validated across ~27,000
    ordinary 6-hourly periods, not just named storms: burst magnitude correlates with forecast
    error even more strongly than total future rain; a pure concentration ratio does not)."""
    vals = [series.get(dt + i * STEP) for i in range(1, k + 1)]
    vals = [v for v in vals if v is not None]
    if len(vals) < 4:
        return 0.0
    best = 0.0
    for i in range(len(vals) - 3):
        best = max(best, sum(vals[i:i+4]))
    return best

# LATE-WINDOW RAIN - see backtest_personal2.py's late_window_rain comment for the full rationale
# and window-length sweep (targets Nicole's documented failure mode: a burst arriving in the very
# last day of the window, which the basin hasn't had time to respond to yet). Must stay IDENTICAL
# to backtest_personal2.py's version - the baked coefficients were fit against this exact feature.
LATE_WINDOW_STEPS = 4

def late_window_rain(series, dt, k, window_steps=LATE_WINDOW_STEPS):
    k_qpf = min(k, QPF_HORIZON_STEPS)
    start = max(1, k_qpf - window_steps + 1)
    total, any_data = 0.0, False
    for i in range(start, k_qpf + 1):
        v = series.get(dt + i * STEP)
        if v is not None: total += v; any_data = True
    return total if any_data else 0.0

def wekiva_forecast(beta, wekiva, wekiva_rain, dt, k):
    v, v1 = wekiva.get(dt), wekiva.get(dt - TREND_LOOKBACK_STEPS * STEP)
    rw = trailing_sum(wekiva_rain, dt)
    frw, any_data = 0.0, False
    for i in range(1, min(k, QPF_HORIZON_STEPS) + 1):
        fv = wekiva_rain.get(dt + i * STEP)
        if fv is not None: frw += fv; any_data = True
    if None in (v, v1, rw) or beta is None: return None
    return beta[0] + beta[1]*v + beta[2]*(v-v1) + beta[3]*rw + beta[4]*frw

# Matches backtest_personal2.py's surge_blend/surge_lagged_feature exactly. The day-5 "bump" was
# deeper than first diagnosed: for k > SURGE_LAG_STEPS the old lookup reached for a Mayport
# reading *between* issue time and target time - unknowable at real forecast time (live surge
# data never extends past "now", confirmed empirically), and the number of still-valid points in
# the smoothing window shrank unpredictably as more of it crossed into the future, which is what
# was actually swinging beta[1]/beta[2] and producing the bump. Fixed by clamping the lookup
# offset at 0 so it never looks past the issue time, in training or live use - see
# backtest_personal2.py's longer comment for the full story. Must stay identical to the
# training-side version or the baked beta[2] coefficient is applied to a differently-computed
# feature.
SURGE_RAMP_START, SURGE_RAMP_END = 12, 28
SURGE_SMOOTH_HALFWIDTH = 2
SURGE_CENTER_FLOOR = -(SURGE_LAG_STEPS - SURGE_RAMP_START)  # -8, see backtest_personal2.py's comment

def surge_blend(k):
    if k <= SURGE_RAMP_START: return 0.0
    if k >= SURGE_RAMP_END: return 1.0
    return (k - SURGE_RAMP_START) / (SURGE_RAMP_END - SURGE_RAMP_START)

def surge_forecast(beta, surge, dt, k):
    src = None
    for back in range(6):  # NOAA's preliminary product can lag by a day or two
        src = surge.get(dt - back * STEP)
        if src is not None: break
    if src is None or beta is None: return None
    blend = surge_blend(k)
    lagged_feat = 0.0
    if blend > 0:
        center = min(SURGE_CENTER_FLOOR, k - SURGE_LAG_STEPS)
        vals = [surge.get(dt + (center + d) * STEP) for d in range(-SURGE_SMOOTH_HALFWIDTH, SURGE_SMOOTH_HALFWIDTH + 1)]
        vals = [v for v in vals if v is not None]
        if vals:
            lagged_feat = blend * (sum(vals) / len(vals))
    return beta[0] + beta[1]*src + beta[2]*lagged_feat

def predict_ahead(beta, series, dt, k, basin_hist, basin_forecast, local_hist, local_forecast,
                   wek_beta, wekiva, wekiva_rain, surge_beta, surge):
    v, v1 = series.get(dt), series.get(dt - TREND_LOOKBACK_STEPS * STEP)
    if v is None or v1 is None or beta is None: return None
    k_qpf = min(k, QPF_HORIZON_STEPS)
    rb, frb = trailing_sum(basin_hist, dt), future_sum(basin_forecast, dt, k_qpf)
    rl, frl = trailing_sum(local_hist, dt), future_sum(local_forecast, dt, k_qpf)
    wf = wekiva_forecast(wek_beta, wekiva, wekiva_rain, dt, k)
    sf = surge_forecast(surge_beta, surge, dt, k)
    if None in (rb, rl, wf, sf): return None
    burst_b = future_max24h(basin_forecast, dt, k_qpf)
    burst_l = future_max24h(local_forecast, dt, k_qpf)
    late_b = late_window_rain(basin_forecast, dt, k)
    late_l = late_window_rain(local_forecast, dt, k)
    xs = [v, v - v1, rb, frb, rl, frl, wf, sf, burst_b, burst_l, late_b, late_l]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))


# Matches backtest_personal2.py's is_storm_regime() exactly - same thresholds, same signals
# (current trend, trailing rain, current surge - all available in a real forecast, no future
# data). See that file's long comment for the full calibration story (tested across 7 holdout
# years, not just 2022; a future-rain-only detector completely missed Ian).
STORM_THRESHOLDS = {'trend_h': 0.17, 'trend_m': 0.12, 'trail_basin': 5.74, 'trail_local': 5.56, 'surge': 1.11}

def is_storm_regime(harney, monroe, basin_hist, local_hist, surge, dt):
    v_h, v1_h = harney.get(dt), harney.get(dt - TREND_LOOKBACK_STEPS * STEP)
    v_m, v1_m = monroe.get(dt), monroe.get(dt - TREND_LOOKBACK_STEPS * STEP)
    trend_h = (v_h - v1_h) if None not in (v_h, v1_h) else None
    trend_m = (v_m - v1_m) if None not in (v_m, v1_m) else None
    trail_b = trailing_sum(basin_hist, dt)
    trail_l = trailing_sum(local_hist, dt)
    src = surge.get(dt)
    return any([
        trend_h is not None and trend_h >= STORM_THRESHOLDS['trend_h'],
        trend_m is not None and trend_m >= STORM_THRESHOLDS['trend_m'],
        trail_b is not None and trail_b >= STORM_THRESHOLDS['trail_basin'],
        trail_l is not None and trail_l >= STORM_THRESHOLDS['trail_local'],
        src is not None and src >= STORM_THRESHOLDS['surge'],
    ])

def _retry(fn, attempts=3, delay=1.0):
    """Concurrent requests to the same host are more prone to a transient connection
    reset/timeout than the project's old fully-serial fetches were - retry a couple of times
    before giving up, same spirit as the rate-limit backoff convention elsewhere in this project."""
    last_exc = None
    for i in range(attempts):
        try:
            return fn()
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            last_exc = e
            if i < attempts - 1:
                time.sleep(delay * (i + 1))
    raise last_exc

def personal2_forecast(max_horizon_steps=MAX_HORIZON_STEPS, bias=None):
    print("Fetching live 6-hourly Harney/Monroe/Wekiva/surge/rain conditions (Personal 2.0)...")
    # All ~10 fetches below hit independent external services (USGS, NOAA CO-OPS, IEM ASOS,
    # api.weather.gov) for a single live snapshot each - safe and much faster to run concurrently
    # (threads, not processes: this is pure I/O wait, not CPU work, so the GIL doesn't matter).
    # This used to be the dominant cost of a live run (~80s serial) - see AGENTS.md.
    jobs = {
        # days=3 (not fetch_usgs_iv_6h's default 20): only TREND_LOOKBACK_STEPS (4 steps = 1 day)
        # of history is ever read back from these three series, plus "today" itself - USGS's iv
        # JSON endpoint's latency scales with the days requested (empirically ~13-15s for 4 days,
        # observed on this project's connection), so asking for 20 days of unused history was
        # needlessly slow. 3 days leaves a safety margin for a stale/missing latest reading.
        'harney': lambda: fetch_usgs_iv_6h('02234000', '00065', days=3),
        'monroe': lambda: fetch_usgs_iv_6h('02234500', '00065', days=3),
        'wekiva': lambda: fetch_usgs_iv_6h('02235000', '00060', days=3),
        'surge': fetch_surge_recent_6h,
        'mlb': lambda: fetch_rain_recent_6h('MLB'),
        'vrb': lambda: fetch_rain_recent_6h('VRB'),
        'xmr': lambda: fetch_rain_recent_6h('XMR'),
        'sfb': lambda: fetch_rain_recent_6h('SFB'),
        'basin_forecast': fetch_basin_forecast_6h,
        'local_forecast': lambda: fetch_rain_forecast_6h(*LOCAL_COORDS),
    }
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        futures = {name: ex.submit(_retry, fn) for name, fn in jobs.items()}
        results = {name: f.result() for name, f in futures.items()}
    harney, monroe, wekiva, surge = results['harney'], results['monroe'], results['wekiva'], results['surge']
    mlb, vrb, xmr, sfb = results['mlb'], results['vrb'], results['xmr'], results['sfb']
    basin_forecast, local_forecast = results['basin_forecast'], results['local_forecast']
    basin_hist = _area_weighted_mean_6h({'MLB': mlb, 'VRB': vrb, 'XMR': xmr})
    local_hist = sfb
    wekiva_rain_hist = sfb  # documented simplification, see module docstring

    today = max(dt for dt in harney if dt in monroe)
    print(f'  reference 6-hour bin: {today}')

    if bias is None:
        last_jesup, _ = p1.latest_jesup_level()
        bias = last_jesup - p1.predict(harney[today] - p1.HARNEY_NAVD88_OFFSET,
                                        monroe[today] - p1.MONROE_NAVD88_OFFSET)
    print(f'  Live bias correction applied: {bias:+.3f} ft')

    storm = is_storm_regime(harney, monroe, basin_hist, local_hist, surge, today)
    print(f'  Regime detected: {"STORM" if storm else "ordinary"} (magnitude-weighted fit {"in use" if storm else "not in use"} at day 1 - see AGENTS.md)')

    # Day 1 (k<=DAY1_STEPS) keeps the original binary regime switch exactly as validated -
    # severity_blend_full_window.py found a per-k continuous blend REGRESSES general RMSE at
    # day 1 specifically (0.073 -> 0.082 ft, driven by ordinary days sitting in the blend's
    # partial zone, not by the named storms - those already land at full weighted either way).
    # Day 2+ uses the continuous severity blend - a clean win or a wash at every day tested,
    # most dramatically for a slow/moderate event like TS Fay at day 7-8 (miss -0.32 -> +0.06 ft,
    # an 81% cut) without the regression on sharp risers (Milton -1.19 ft unchanged) that sank
    # the earlier excess-over-threshold version. See AGENTS.md's "delta-magnitude severity blend"
    # section for the full validation (test_delta_severity_blend.py, severity_blend_full_window.py).
    DAY1_STEPS = 4
    # ft - RE-SWEPT after the bias-decay fix shipped; see backtest_personal2.py's own comment and
    # AGENTS.md for the full sweep (rapid-side metrics plateau below BLEND_HIGH~0.5, normal-day
    # cost keeps growing past that point with no further rapid-side benefit - 0.1/0.5 sits right
    # at the plateau's edge).
    BLEND_LOW, BLEND_HIGH = 0.1, 0.5
    # Decay the live bias anchor over the forecast horizon instead of projecting it forward
    # unchanged - a snapshot bias isn't a persistent offset; during Ian's onset it spiked to
    # +2.07 ft and decayed to +0.36 ft within 2 days. half_life=8.0 days dominated every other
    # candidate swept (0.5-64 days) on both rapid-rise and normal-day mean error at every horizon,
    # verified against Nicole too, not just Ian - see AGENTS.md's "bias decay" section and
    # backtest_personal2.decayed_bias()'s own docstring (this mirrors that, not imported, per this
    # file's no-dependency-on-the-validation-harness convention).
    BIAS_HALF_LIFE_DAYS = 8.0

    # Out-of-training-envelope flag (idea #4 from the "what are we missing" investigation):
    # Ian's onset-moment undershoot was confirmed 3 independent ways (bias-decay, PDSI, rain-
    # acceleration) to be a genuine out-of-training-distribution extrapolation limit, not a
    # fixable feature gap - so flag it as a confidence signal instead of chasing the point
    # forecast further. test_envelope_flag.py validated this directly: comparing live future-rain
    # inputs against the max ever seen in training correctly flags Ian's onset window with ZERO
    # false positives across 1381 normal-day samples in the 2022 holdout. Baked via
    # bake_rain_envelope.py (max future_sum at each lead k, over TRAIN_2022_EXCLUDED).
    TRAIN_FRB_MAX = {1: 6.640, 2: 13.040, 3: 17.530, 4: 19.826, 5: 24.230, 6: 25.190, 7: 28.236,
        8: 29.196, 9: 30.156, 10: 31.116, 11: 32.076, 12: 33.030, 13: 33.670, 14: 33.709,
        15: 33.954, 16: 33.954, 17: 33.954, 18: 33.954, 19: 33.954, 20: 33.954, 21: 33.954,
        22: 33.954, 23: 33.954, 24: 33.954, 25: 33.954, 26: 33.954, 27: 33.987, 28: 34.018,
        29: 34.018, 30: 34.018, 31: 34.459, 32: 34.459}
    TRAIN_FRL_MAX = {1: 5.490, 2: 8.690, 3: 9.270, 4: 9.740, 5: 10.940, 6: 11.510, 7: 12.050,
        8: 12.610, 9: 12.740, 10: 12.900, 11: 13.440, 12: 14.000, 13: 14.100, 14: 14.160,
        15: 14.260, 16: 14.830, 17: 14.960, 18: 15.020, 19: 15.020, 20: 15.560, 21: 15.790,
        22: 15.790, 23: 15.960, 24: 16.850, 25: 16.950, 26: 16.970, 27: 16.990, 28: 16.990,
        29: 17.810, 30: 17.900, 31: 17.920, 32: 17.920}
    envelope_breaches = []
    severity_flags = []
    # Expected-error calibration: |error|(in) = A + B*severity + C*k, fit on a full historical
    # sweep (2008-2026, every 3rd day, k in 16/32 steps) excluding 2022/2026 as holdouts - the
    # STRONGEST and most reliable warning signal found after three other approaches failed (a
    # signed-residual regression on antecedent conditions, a trailing-rain-volume threshold, and
    # recent-forecast-error persistence - see AGENTS.md's "residual-prediction investigation" for
    # the full honest record of what didn't work and why). `severity` here is NOT a new
    # computation - it's the exact same ordinary-vs-storm divergence this function already
    # computes to set the blend weight below, just also used as a confidence signal. Validated
    # out-of-sample on both a genuine holdout year and the 2026 event itself: correlation with
    # real |error| actually STRENGTHENS out of sample (+0.40 train, +0.34 2022 holdout, +0.69 on
    # 2026) rather than degrading - the opposite of what overfitting looks like. Flagged whenever
    # severity exceeds BLEND_HIGH (already-established as "fully in storm mode," not a new
    # threshold invented for this).
    ERROR_FLAG_A, ERROR_FLAG_B, ERROR_FLAG_C = 0.091, 1.856, 0.0478  # inches

    print(f'{"Lead (6h steps)":>16}{"days":>7}{"harney":>9}{"monroe":>9}{"jesup (pred)":>14}')
    traj = []
    for k in range(1, max_horizon_steps + 1):
        h_ord = predict_ahead(HARNEY_BETA_ORDINARY[k], harney, today, k, basin_hist, basin_forecast,
                               local_hist, local_forecast, WEK_BETA_ORDINARY[k], wekiva,
                               wekiva_rain_hist, SURGE_BETA_H_ORDINARY[k], surge)
        h_st = predict_ahead(HARNEY_BETA_STORM[k], harney, today, k, basin_hist, basin_forecast,
                              local_hist, local_forecast, WEK_BETA_STORM[k], wekiva,
                              wekiva_rain_hist, SURGE_BETA_H_STORM[k], surge)
        m_ord = predict_ahead(MONROE_BETA_ORDINARY[k], monroe, today, k, basin_hist, basin_forecast,
                               local_hist, local_forecast, WEK_BETA_ORDINARY[k], wekiva,
                               wekiva_rain_hist, SURGE_BETA_M_ORDINARY[k], surge)
        m_st = predict_ahead(MONROE_BETA_STORM[k], monroe, today, k, basin_hist, basin_forecast,
                              local_hist, local_forecast, WEK_BETA_STORM[k], wekiva,
                              wekiva_rain_hist, SURGE_BETA_M_STORM[k], surge)
        if None in (h_ord, h_st, m_ord, m_st):
            continue
        severity = max(abs(h_ord - harney[today]), abs(m_ord - monroe[today]))
        if k <= DAY1_STEPS:
            blend = 1.0 if storm else 0.0
        else:
            blend = 0.0 if severity <= BLEND_LOW else (
                1.0 if severity >= BLEND_HIGH else (severity - BLEND_LOW) / (BLEND_HIGH - BLEND_LOW))
        h_k = blend * h_st + (1 - blend) * h_ord
        m_k = blend * m_st + (1 - blend) * m_ord
        # HARNEY_BETA/MONROE_BETA predict each gauge's OWN future stage from its OWN native-datum
        # history (no cross-term with the other gauge), so subtracting the fixed NAVD88 offset
        # from the native-datum output is an exact conversion - no re-baking needed (see
        # predict_jesup_crest.py's module docstring for the full migration story and the algebra).
        h_k -= p1.HARNEY_NAVD88_OFFSET
        m_k -= p1.MONROE_NAVD88_OFFSET
        j_k = p1.predict(h_k, m_k) + bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)  # k/4: steps -> days (4 steps/day)
        traj.append((k, h_k, m_k, j_k, severity))
        print(f'{k:>16}{k/4:>7.2f}{h_k:>9.2f}{m_k:>9.2f}{j_k:>14.2f}')

        k_qpf = min(k, QPF_HORIZON_STEPS)
        frb = future_sum(basin_forecast, today, k_qpf)
        frl = future_sum(local_forecast, today, k_qpf)
        if (frb is not None and frb > TRAIN_FRB_MAX[k]) or (frl is not None and frl > TRAIN_FRL_MAX[k]):
            envelope_breaches.append((k, frb, frl))

        if severity > BLEND_HIGH:
            expected_error_in = ERROR_FLAG_A + ERROR_FLAG_B * severity + ERROR_FLAG_C * k
            severity_flags.append((k, severity, expected_error_in))

    if envelope_breaches:
        print()
        print('WARNING: forecast rain exceeds anything seen in training at the lead time(s) below -')
        print('  this model is EXTRAPOLATING beyond its validated range there, not interpolating.')
        print('  Treat the point forecast at these leads as lower-confidence than elsewhere:')
        for k, frb, frl in envelope_breaches:
            print(f'    day {k/4:.2f}: forecast basin rain={frb:.2f}in (train max {TRAIN_FRB_MAX[k]:.2f}in)  '
                  f'local rain={frl:.2f}in (train max {TRAIN_FRL_MAX[k]:.2f}in)')

    if severity_flags:
        print()
        print('CONFIDENCE NOTE: the ordinary/storm regime disagreement is elevated at the lead time(s)')
        print('  below - historically this has meant larger-than-typical error there (validated')
        print('  out-of-sample; see AGENTS.md). Typical day: ~1.8in; flagged days below:')
        for k, severity, expected_error_in in severity_flags:
            print(f'    day {k/4:.2f}: severity={severity:.2f}  expected error this large: ~{expected_error_in:.1f}in')

    if traj:
        peak = max(traj, key=lambda row: row[3])
        print()
        print(f'Personal 2.0 predicted crest: {peak[3]:.2f} ft, {peak[0]/4:.2f} days out')
        print('  Independent cross-check against both the NWS-based forecast and Personal 1.0 -')
        print('  better general accuracy, but NOT uniformly better at storm crests (see this')
        print('  file\'s docstring). Where all three disagree, that disagreement is informative.')
        _archive_trajectory(today, traj)
    return traj, today

def _archive_trajectory(today, traj):
    """Archives this cycle's own REAL computed trajectory - what the live model actually said, not
    a later reconstruction - so build_storm_overlay_charts.py can show real historical predictions
    directly instead of reconstructing them. Per explicit user request/simplification: a
    retrospective reconstruction (predict_ahead() against backtest_personal2.py's real-observed-
    rain series) can't know what the live NOAA QPF forecast actually said at some past issue_dt for
    days that, as of today, haven't happened yet - it silently understates that forecast's own
    future portion. Saving the real thing every cycle sidesteps that leakage question entirely, at
    the cost of only covering cycles from whenever this shipped onward."""
    try:
        archive = json.load(open(P2_TRAJECTORY_ARCHIVE_PATH))
    except FileNotFoundError:
        archive = {}
    archive[today.isoformat()] = [[(today + k * STEP).isoformat(), j_k] for k, h_k, m_k, j_k, severity in traj]
    cutoff = today - datetime.timedelta(days=P2_TRAJECTORY_ARCHIVE_RETENTION_DAYS)
    archive = {k: v for k, v in archive.items() if datetime.datetime.fromisoformat(k) >= cutoff}
    json.dump(archive, open(P2_TRAJECTORY_ARCHIVE_PATH, 'w'))


if __name__ == '__main__':
    personal2_forecast()
