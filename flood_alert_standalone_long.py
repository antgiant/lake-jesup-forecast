"""
flood_alert_standalone_long.py - single-file version of flood_alert.py for a-Shell's "execute
long" mode (a noninteractive command with extended background runtime - output is returned when
it finishes, but iOS kills the task if it goes more than 30 seconds without reporting progress -
confirmed on-device, not documented anywhere findable in advance). A script reports progress via
`progress <value> <label>`, invoked through `os.system` (NOT `subprocess` - a-Shell's sandboxed
Python doesn't support real fork/exec the way desktop Python does; `os.system` is what actually
dispatches to a-Shell's own command table) with both streams redirected to /dev/null so it never
pollutes the script's real returned output. flood_alert_standalone.py (the original, for iOS
Shortcuts' time-limited "Run Script" action) deliberately CUT Personal 2.0 out entirely because its
live fetch (~80s of a ~100s+ total run) blew past that action's hard execution limit. This file is
the opposite tradeoff: now that a-Shell can run long as long as it hears a heartbeat at least every
30s, Personal 2.0 is back (restoring the dual-model comparison flood_alert.py still does), reported
via a background thread that calls `progress` every 10s (a 3x safety margin) for the whole run.

Bundles everything needed for BOTH forecast paths, all pure stdlib Python (urllib/json/math/struct/
datetime/time/re) - no pip packages needed:
  - Personal 1.0's translation formula + NWS/USGS/Jesup fetches (predict_jesup_crest.py, verbatim)
  - HEFS chart parsing for NWS's own forecast uncertainty (hefs_parse.py, verbatim)
  - Personal 2.0's full live staged-model pipeline - regime detector, both STORM/ORDINARY baked
    coefficient sets, ASOS rain dedup (predict_jesup_personal2.py + baked_personal2_coefficients.py
    + fetch_asos_6h.py, verbatim) - as of this writing.

IMPORTANT: this is a SNAPSHOT, not a live link to the project. If the models are retrained or
fixed later, this file will drift out of date silently (it won't error, it'll just use stale
coefficients/logic). Re-generate it from the main project rather than hand-patching it piecemeal.

flood_alert.py (the multi-file version) and flood_alert_standalone.py (the NWS-only, time-limited
version) have been retired - archived under archive/, no longer run or maintained - since this
file is now the only alert script actually used day-to-day. No cross-file sync needed going
forward; this file's own alert-line logic just needs to stay internally consistent (see
reporting_sanity_check() below).

Checks the live NWS AND Personal 2.0 forecasts against property-elevation thresholds (shed/water
meter/well pump/garage/back porch/house) and prints a plain-text warning: one line for the highest
threshold ALREADY passed by the real, live Jesup reading (if any), followed by one line for EVERY
remaining threshold above that point showing meaningful risk from either model - not just the
single most severe one, per an explicit correction: a user wanted the odds/dates for every tier
with real odds, including ones in between (water meter, well pump, etc.), not just the worst one
implied by a higher tier's odds. If both models show meaningful risk for a given tier, both
percentages are shown on that tier's line (higher as primary, lower in parentheses as secondary).

NEW vs. every earlier version of this alert: if the highest threshold has ALREADY been exceeded by
the real, live Jesup reading (not a forecast - actual telemetry), this reports "already past X by Y
ft" instead of a percentage framing - "100% chance of shed contact on [a day in the past]" is a
confusing way to describe something that has already happened; "already past shed contact by 6 IN"
says the same true thing more clearly. See _report_flood_status() for the exact logic and
reporting_sanity_check() (run at import time, never silently skipped) for why every active tier
above the passed point is guaranteed to get its own line, regardless of which thresholds/models are
active.

SETUP for a-Shell: just this one file. Must be launched via a-Shell's "execute long" command (NOT
the quick "Run Script" action flood_alert_standalone.py uses) - point it at
`python3 flood_alert_standalone_long.py` (lowercase `python3` - a capital `P` is a different,
nonexistent command and fails before this script ever runs, with a generic "Command exited with
status 2" and no traceback, which is exactly what happens if the file itself can't be found/run at
all) and use the returned output as the notification text. This file calls `progress <value>/1000
<label>` (a literal "N/1000" fraction string plus a status label, e.g. `progress 420/1000 "Personal
2.0 model complete"` - several earlier guesses were wrong before the user found the real signature
on-device) every 10s for the whole run via a background thread; running it anywhere `progress`
isn't on PATH (e.g. this desktop project during development) is harmless - the heartbeat silently
does nothing instead of crashing the real alert
check.

THRESHOLDS are this user's own property elevations (Jesup water level, ft - same scale as the
rest of this project; Ian's historical peak was 8.74 ft). All six property features (shed, water
meter, well pump electric, garage, back porch, house) are now real alert tiers, not just chart
reference lines - a user caught that the first version silently dropped WATER_METER_FT/
WELL_PUMP_FT/BACK_PORCH_FT from THRESHOLDS entirely, so the alert never said anything about them
even once the water level was closing in on one. HOUSE_FT used to be derived as GARAGE_FT + 12.5in
on the assumption the two always sit that fixed distance apart; both are now independently,
precisely re-measured, and no longer do (11.82in apart, not 12.5in) - HOUSE_FT is its own number
now, not a formula.
"""
import math, datetime, io, contextlib, urllib.request, urllib.error, json, struct, time, zlib, re
import os, shlex, sys
import concurrent.futures

# ===========================================================================
# PROPERTY THRESHOLDS - this is YOUR OWN property's flood elevations, not shipped with the repo.
# Copy personal_thresholds.example.py to ../personal_thresholds.py (one directory up, next to
# this repo's own folder - never inside it, so it can never be accidentally committed) and fill
# in your own property's measured elevations (same NAVD88/Jesup-level scale as the rest of this
# project).
# ===========================================================================
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import personal_thresholds as _pt
except ImportError:
    raise ImportError(
        "personal_thresholds.py not found one directory up from this repo. Copy "
        "personal_thresholds.example.py to ../personal_thresholds.py and fill in your own "
        "property's measured elevations before running this script.")
SHED_FT = _pt.SHED_FT
WATER_METER_FT = _pt.WATER_METER_FT
WELL_PUMP_FT = _pt.WELL_PUMP_FT
GARAGE_FT = _pt.GARAGE_FT
BACK_PORCH_FT = _pt.BACK_PORCH_FT
HOUSE_FT = _pt.HOUSE_FT
# Optional (added 2026-12-19) - absent from older/example personal_thresholds files, so read with getattr.
BACK_PORCH_AC_FT = getattr(_pt, 'BACK_PORCH_AC_FT', None)
SEPTIC_TANK_FT = getattr(_pt, 'SEPTIC_TANK_FT', None)

THRESHOLDS = [
    (SHED_FT, '⚠️', 'shed contact'),
    (WATER_METER_FT, '⚠️', 'water meter submersion'),
    (WELL_PUMP_FT, '⚡‼️', 'well pump electric submersion'),
    (GARAGE_FT, '‼️', 'garage entry'),
    (BACK_PORCH_FT, '‼️', 'back porch entry'),
    (HOUSE_FT, '❌⚠️‼️', '\U0001f3e1 entry'),
]
if BACK_PORCH_AC_FT is not None:
    THRESHOLDS.append((BACK_PORCH_AC_FT, '⚡‼️', 'back porch A/C unit'))
if SEPTIC_TANK_FT is not None:
    THRESHOLDS.append((SEPTIC_TANK_FT, '⚠️‼️', 'septic tank'))
THRESHOLDS.sort(key=lambda t: t[0])  # the alert logic below indexes THRESHOLDS assuming ascending order
MIN_REPORT_PCT = 1  # don't bother reporting below this - noise, not signal

def ft_in(value_ft):
    """'9 FT 1 IN' - whole feet and inches, rounded, carry handled. Every other number this
    project ever shows a person (social card, dashboard) already uses this convention - a user
    caught that this file's alert text was still printing raw decimal feet ("9.08 ft") instead."""
    total_in = round(value_ft * 12)
    f, i = divmod(total_in, 12)
    return f'{f} FT {i} IN'

def _format_delta_inches(total_in):
    """Compact delta format: '6 IN' or '1 FT 4 IN' - no leading '0 FT' the way ft_in() would show
    for a sub-1ft difference, since a delta (how much something was exceeded BY) reads oddly with
    a '0 FT' prefix the way an absolute height never does."""
    if total_in < 12:
        return f'{total_in} IN'
    f, i = divmod(total_in, 12)
    return f'{f} FT {i} IN' if i else f'{f} FT'

def delta_ft_in(value_ft):
    return _format_delta_inches(round(value_ft * 12))

# ===========================================================================
# Progress reporting for a-Shell's "execute long" mode
# ===========================================================================
# Real mechanism, confirmed by the user actually digging it up over several rounds of on-device
# testing (every detail below was wrong at least once before this): `progress <value>/<total>
# "<label>"` (e.g. `progress 420/1000 "Downloading"` - a literal "N/1000" fraction STRING, not a
# bare integer or percent), invoked via os.system (NOT subprocess - a-Shell's sandboxed Python
# doesn't support real fork/exec the way desktop Python does; os.system is what actually dispatches
# to a-Shell's own command table), with both streams redirected to /dev/null so a progress call
# never pollutes the script's real output. Also confirmed: iOS kills the task if `progress` isn't
# called at least once every 30 seconds.
#
# A BACKGROUND THREAD CALLING THIS DOES NOT WORK. Tried first (a daemon thread pinging every 10s,
# independent of whichever fetch was slow) - on-device, the task still timed out at 30s stuck
# showing the very first (main-thread, pre-loop) call's value and label the entire time, meaning
# every one of the background thread's own ticks was silently ineffective. a-Shell's progress
# mechanism apparently only registers calls made from the MAIN thread (plausible for a sandboxed
# iOS shell - UI-touching operations are commonly main-thread-only). Fixed by moving every progress
# call onto the main thread itself: `_wait_for()` below calls `future.result(timeout=...)` in a
# polling loop instead of a single blocking call, calling `report_progress()` from the main thread
# both before the first wait and again after every timeout - so liveness is reported by the same
# thread that's actually doing the waiting, with no second thread involved at all.
POLL_SECONDS = 8.0  # comfortably under the 30s kill window even if one report_progress() call itself is slow

def report_progress(fraction, label):
    """Verbatim from the user's own on-device finding, `fraction` formatted as "<value>/1000" per
    the recommended usage (e.g. "420/1000"), not a bare number - `shlex.join` still quotes/escapes
    both arguments safely even though this one contains a `/`. Must be called from the main thread
    - see the module-level note above for why."""
    command = shlex.join(["progress", fraction, label])
    return os.system(f"{command} > /dev/null 2>&1")

def report_progress_indeterminate(label):
    """`progress --indeterminate "<label>"` - the documented mode for work with no measurable
    sub-progress (holzschu/a-shell#1060), used for Personal 2.0's own ~80s live fetch below, which
    has no finer-grained signal available from inside it. A static fraction that sits frozen at
    the same value for the entire ~80s wait looks exactly like a hung script even though it isn't
    (confirmed live: it made the user nervous, even on a run that succeeded) - indeterminate mode
    says "actively working, no percentage available" instead, which is the true state."""
    command = shlex.join(["progress", "--indeterminate", label])
    return os.system(f"{command} > /dev/null 2>&1")

def _report(pct, label):
    """Thin wrapper so a failed/unavailable `progress` command (e.g. running this outside a-Shell)
    never crashes the real alert check - a liveness nice-to-have, not a requirement."""
    try:
        report_progress(f'{max(1, min(1000, int(pct)))}/1000', label)
    except Exception:
        pass

def _report_indeterminate(label):
    try:
        report_progress_indeterminate(label)
    except Exception:
        pass

def _wait_for(future, pct, label, poll=POLL_SECONDS, indeterminate=False):
    """Blocks until `future` completes, same as a plain `.result()` call, but polls in short
    slices FROM THE MAIN THREAD so a progress report can land between slices without a second
    thread involved (see the module-level note above for why that matters here). Reports once
    immediately (covering the wait about to start) and again after every poll timeout.
    `indeterminate=True` uses `--indeterminate` instead of a static fraction (see
    report_progress_indeterminate's docstring) - `pct` is still accepted but unused in that case,
    to keep every call site's signature the same shape."""
    report = (lambda: _report_indeterminate(label)) if indeterminate else (lambda: _report(pct, label))
    report()
    while True:
        try:
            return future.result(timeout=poll)
        except concurrent.futures.TimeoutError:
            report()

# ===========================================================================
# Personal 1.0 (predict_jesup_crest.py) - translation formula + live fetches
# ALL ELEVATIONS NAVD88 - see predict_jesup_crest.py's module docstring for the full migration
# story. Harney/Monroe's USGS "gage height" (parameter 00065) and NWS's published forecast are
# both that station's own unlabeled native datum, not NAVD88 - native = NAVD88 + these constants
# (exact, zero variance, confirmed 2011-2026 via USGS parameter 63160). Jesup's own SJRWMD
# telemetry already reports in NAVD88 (confirmed independently), so it needs no shift.
# ===========================================================================
HARNEY_NAVD88_OFFSET = 1.300
MONROE_NAVD88_OFFSET = 0.950

BETA0, BETA_HARNEY, BETA_MONROE, BETA_INTERACTION = (
    -0.04355109920392117, 0.2550947139173086, 0.6537913462343917, 0.00922870017682509)

MAYPORT_SURGE_STATION = '8720218'
UPPER_BASIN_STATIONS = {'MLB': 0.3, 'VRB': 0.5, 'XMR': 0.2}
UPPER_BASIN_COORDS = {'MLB': (28.1028, -80.6450), 'VRB': (27.6556, -80.4178), 'XMR': (28.4675, -80.5469)}
LOCAL_STATION = 'SFB'
LOCAL_COORDS = (28.78333, -81.25)

# Lead-time-dependent translation-step error (translation_rmse_by_lag.json, verbatim - see
# check_translation_error_growth.py). NOT the flat global/unconditional RMSE (0.155 ft) this
# project documents elsewhere as a same-day fit-quality reference - that number mixes residuals
# across 28 years/conditions with no per-point bias correction, which is wrong to add as a
# constant floor on a forecast that starts from a LIVE bias correction anchored to today's exact
# observed Jesup level. This curve instead measures how fast predict(harney,monroe)+bias's
# residual against the REAL (not forecasted) Harney/Monroe/Jesup grows as days pass after that
# bias-anchor - starts at 0.0 and grows to ~0.086 ft by day 14, much smaller than 0.155 near-term.
TRANSLATION_RMSE_CURVE = {0: 0.0, 1: 0.0391, 2: 0.0544, 3: 0.061, 4: 0.0647, 5: 0.0678, 6: 0.0704,
                          7: 0.0726, 8: 0.0749, 9: 0.0773, 10: 0.0795, 11: 0.0813, 12: 0.0829,
                          13: 0.0844, 14: 0.0857}
_translation_rmse_max_lag = max(TRANSLATION_RMSE_CURVE)
def translation_rmse(days_ahead):
    lo = max(0, min(_translation_rmse_max_lag, int(round(days_ahead))))
    return TRANSLATION_RMSE_CURVE[lo]

def predict(harney, monroe):
    return BETA0 + BETA_HARNEY * harney + BETA_MONROE * monroe + BETA_INTERACTION * harney * monroe

# Algebraic inverses of predict() - solve for harney (resp. monroe) holding the other two readings
# fixed. Used below for a cross-lake "2 of 3 votes" outlier check on the single latest reading of
# each lake - duplicated from data_store.py's own copy (this file must stay single-file/stdlib-only
# for iOS Shortcuts, so it can never import that module; see data_store.py for the full writeup and
# the historical-residual calibration behind the threshold constants below).
def invert_harney(monroe, jesup):
    return (jesup - BETA0 - BETA_MONROE * monroe) / (BETA_HARNEY + BETA_INTERACTION * monroe)

def invert_monroe(harney, jesup):
    return (jesup - BETA0 - BETA_HARNEY * harney) / (BETA_MONROE + BETA_INTERACTION * harney)

# Calibrated from the real 30-year Harney/Monroe/Jesup daily-mean record (n=10855 days, NAVD88):
# worst-ever daily residual is 0.75 ft for Jesup vs predict(H,M), 1.04 ft for Monroe vs
# invert_monroe(H,J), 2.53 ft for Harney vs invert_harney(M,J) - all on the same date (Ian
# 2022-09-29). Harney's is NOT a typo: BETA_HARNEY is small, so solving for it amplifies ordinary
# model noise ~4x - a tight Harney threshold would misfire on completely normal data, so it's a
# deliberately coarse, last-resort net rather than a sensitive detector like the other two. Each
# threshold is set just above that direction's actual worst-case-in-30-years residual, comfortably
# below the ~1.4 ft live incident (Jesup's SJRWMD gauge waking up from an outage with a bad reading)
# that this whole check exists to catch.
JESUP_RESIDUAL_THRESHOLD_FT = 0.9
MONROE_RESIDUAL_THRESHOLD_FT = 1.2
HARNEY_RESIDUAL_THRESHOLD_FT = 3.0

def cross_check_lakes(harney, monroe, jesup):
    """Returns (harney, monroe, jesup) with any one reading that disagrees with what the OTHER TWO
    imply about it (via predict()/invert_harney()/invert_monroe()) replaced by the formula's own
    implied value. Sequenced Jesup-first against the raw H/M - Harney/Monroe's continuous USGS
    telemetry has never shown the wakes-up-with-a-bad-reading failure mode this was built for, while
    Jesup's SJRWMD telemetry demonstrably has - then Harney and Monroe are each checked against each
    other plus the now-corrected Jesup, so a bad Jesup reading can't loop back and falsely implicate
    a perfectly good Harney/Monroe reading. (A genuinely bad Harney or Monroe reading at the same
    moment Jesup also looks wrong isn't disambiguated by this - not a scenario this project's live
    history has ever actually produced.)"""
    j_implied = predict(harney, monroe)
    if abs(jesup - j_implied) > JESUP_RESIDUAL_THRESHOLD_FT:
        jesup = j_implied
    h_implied = invert_harney(monroe, jesup)
    if abs(harney - h_implied) > HARNEY_RESIDUAL_THRESHOLD_FT:
        harney = h_implied
    m_implied = invert_monroe(harney, jesup)
    if abs(monroe - m_implied) > MONROE_RESIDUAL_THRESHOLD_FT:
        monroe = m_implied
    return harney, monroe, jesup

def fetch(url, timeout=30):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode()

def latest_instantaneous(site, parm='00065', navd88_offset=0.0):
    # P3D (not P1D): still just returns the single most recent valid reading in the window, but
    # tolerates a short telemetry gap (caught live: Harney had a ~19-hour reporting gap).
    url = f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd={parm}&period=P3D&format=rdb'
    text = fetch(url)
    last = None
    for line in text.splitlines():
        if line.startswith('USGS'):
            parts = line.split('\t')
            if len(parts) >= 5 and parts[1] == site and parts[4] not in ('', 'Ice', 'Eqp'):
                last = float(parts[4])
    if last is None:
        raise RuntimeError(f'no recent instantaneous reading for site {site}')
    return last - navd88_offset

def latest_jesup_level():
    """Reads Lake Jesup's level from the SJRWMD telemetry Zarr API (station SW_00141_LJESOV)."""
    BASE = 'https://mdp.sjrwmd.com/data/internet/timeseries/00141/SW_00141_LJESOV/Water_Level/Cmd_E/'

    def sjrwmd_fetch(path):
        with urllib.request.urlopen(BASE + path, timeout=30) as r:
            return r.read()

    def lz4(data, expected):
        out = bytearray(); i = 0
        while i < len(data):
            token = data[i]; i += 1
            literal = token >> 4
            if literal == 15:
                while True:
                    n = data[i]; i += 1; literal += n
                    if n != 255: break
            out.extend(data[i:i+literal]); i += literal
            if i == len(data): break
            offset = data[i] | data[i+1] << 8; i += 2
            if not offset or offset > len(out): raise ValueError('Invalid LZ4 offset')
            length = (token & 15) + 4
            if (token & 15) == 15:
                while True:
                    n = data[i]; i += 1; length += n
                    if n != 255: break
            for _ in range(length): out.append(out[-offset])
        if len(out) != expected: raise ValueError('Unexpected LZ4 block length')
        return out

    def decompress(blob):
        version, codec_version, flags, typesize, nbytes, blocksize, cbytes = struct.unpack_from('<BBBBIII', blob)
        if version != 2 or flags != 33 or typesize not in (4, 8) or cbytes != len(blob):
            raise ValueError('Unsupported Blosc format; the source may have changed')
        blocks = (nbytes + blocksize - 1) // blocksize
        result = bytearray()
        for block in range(blocks):
            pos = struct.unpack_from('<I', blob, 16 + block*4)[0]
            size = min(blocksize, nbytes - block*blocksize)
            streams = typesize if size == blocksize else 1
            part_size = size // streams
            shuffled = bytearray()
            for _ in range(streams):
                length = struct.unpack_from('<I', blob, pos)[0]; pos += 4
                data = blob[pos:pos+length]; pos += length
                shuffled.extend(data if length == part_size else lz4(data, part_size))
            unshuffled = bytearray(size)
            for byte in range(typesize):
                unshuffled[byte::typesize] = shuffled[byte*(size//typesize):(byte+1)*(size//typesize)]
            result.extend(unshuffled)
        return result

    tm = json.loads(sjrwmd_fetch('time/.zarray')); dm = json.loads(sjrwmd_fetch('data/.zarray'))
    n = tm['shape'][0]; size = tm['chunks'][0]
    chunk, offset = divmod(n - 1, size)
    times = decompress(sjrwmd_fetch('time/' + str(chunk)))
    values = decompress(sjrwmd_fetch('data/' + str(chunk) + '.0'))
    for i in range(offset, -1, -1):
        t = struct.unpack_from('<i', times, i*4)[0]
        height, quality = struct.unpack_from('<dd', values, i*16)
        if t > 0 and math.isfinite(height) and quality != 0:
            return height, datetime.datetime.fromtimestamp(t, datetime.timezone.utc).astimezone()
    raise RuntimeError('no usable Jesup reading found')

def nws_forecast(lid, navd88_offset=0.0):
    url = f'https://api.water.noaa.gov/nwps/v1/gauges/{lid}/stageflow/forecast'
    data = json.loads(fetch(url))
    return {p['validTime']: p['primary'] - navd88_offset for p in data['data']}, data['issuedTime']

def _retry(fn, attempts=3, delay=1.0):
    last_exc = None
    for i in range(attempts):
        try:
            return fn()
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            last_exc = e
            if i < attempts - 1:
                time.sleep(delay * (i + 1))
    raise last_exc

# per_horizon_rmse_personal2.json, verbatim. Shared by BOTH the NWS fallback sigma (if HEFS chart
# parsing fails entirely) AND Personal 2.0's own sigma curve - same convention flood_alert.py uses
# (one empirical error curve, not two), looked up by 6-hour step (days_ahead*4 for NWS, k directly
# for Personal 2.0 - see sigma_for_step below).
RMSE_CURVE = {1: 0.13543157540447598, 2: 0.13129644113592365, 3: 0.13006415570886123, 4: 0.12983364619838672, 5: 0.12839803624308738, 6: 0.12774831218011756, 7: 0.12986119588725717, 8: 0.13219891848151377, 9: 0.13479566687828487, 10: 0.13813893016894715, 11: 0.1431856005356158, 12: 0.14807858062614804, 13: 0.1531306626193118, 14: 0.15883760255228627, 15: 0.1656150335201077, 16: 0.17203060968469314, 17: 0.178371900633868, 18: 0.18528802111103304, 19: 0.19350881731604513, 20: 0.2012743416381964, 21: 0.2089787013438232, 22: 0.2155100617968521, 23: 0.2232966258685435, 24: 0.22895357414919218, 25: 0.23457663434667705, 26: 0.23977542815587852, 27: 0.2457595114933979, 28: 0.252115834949714, 29: 0.2587059741741512, 30: 0.2647370552664825, 31: 0.27092594618842286, 32: 0.27418060235444947}

def sigma_for_step(step):
    lo = max(1, min(max(RMSE_CURVE), int(round(step))))
    return RMSE_CURVE[lo]

# ===========================================================================
# HEFS chart parsing (hefs_parse.py, verbatim) - NWS's real forecast uncertainty is only
# published as a PNG chart image (no numeric probabilistic API exists for these gauges -
# verified against NWS's own OpenAPI spec). This decodes it (pure stdlib, zlib only) and reads
# off percentile bands by pixel color, calibrated against the gauge's own known flood-category
# stage lines (y-axis) and the chart's Observed/Days1-3/Days4-10 background shading (x-axis).
# Fragile by nature (NOAA could change layout/colors without notice) - every assumption is
# checked and raises HefsParseError rather than silently returning wrong numbers, so main() can
# fall back cleanly to the model-based uncertainty curve and say so, not hide it.
# ===========================================================================
class HefsParseError(Exception):
    pass

def _hefs_paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc: return a
    if pb <= pc: return b
    return c

def _hefs_decode_png(data):
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise HefsParseError('not a PNG file')
    pos = 8
    width = height = bitdepth = colortype = None
    idat = bytearray()
    while pos < len(data):
        length = struct.unpack('>I', data[pos:pos+4])[0]
        ctype = data[pos+4:pos+8]
        chunk = data[pos+8:pos+8+length]
        if ctype == b'IHDR':
            width, height, bitdepth, colortype = struct.unpack('>IIBB', chunk[:10])
        elif ctype == b'IDAT':
            idat.extend(chunk)
        elif ctype == b'IEND':
            break
        pos += 8 + length + 4
    if colortype == 6: channels = 4
    elif colortype == 2: channels = 3
    else: raise HefsParseError(f'unsupported PNG colortype {colortype} (expected RGB/RGBA)')
    if bitdepth != 8:
        raise HefsParseError(f'unsupported PNG bit depth {bitdepth} (expected 8)')
    raw = zlib.decompress(bytes(idat))
    bpp = channels
    stride = width * bpp
    rows = []
    prev = bytearray(stride)
    i = 0
    for _ in range(height):
        ft = raw[i]; i += 1
        line = bytearray(raw[i:i+stride]); i += stride
        if ft == 1:
            for x in range(bpp, stride): line[x] = (line[x] + line[x-bpp]) & 0xFF
        elif ft == 2:
            for x in range(stride): line[x] = (line[x] + prev[x]) & 0xFF
        elif ft == 3:
            for x in range(stride):
                a = line[x-bpp] if x >= bpp else 0
                line[x] = (line[x] + (a + prev[x]) // 2) & 0xFF
        elif ft == 4:
            for x in range(stride):
                a = line[x-bpp] if x >= bpp else 0
                c = prev[x-bpp] if x >= bpp else 0
                line[x] = (line[x] + _hefs_paeth(a, prev[x], c)) & 0xFF
        rows.append(line)
        prev = line
    pixels = []
    for line in rows:
        row = []
        for x in range(width):
            o = x * bpp
            row.append((line[o], line[o+1], line[o+2]))
        pixels.append(row)
    return width, height, pixels

_HEFS_BG_COLORS = [(255, 255, 255), (240, 240, 240), (237, 254, 254)]
_HEFS_FLOOD_LINE_COLORS = {
    'major': (201, 38, 201), 'moderate': (242, 38, 38),
    'minor': (242, 160, 79), 'action': (242, 203, 38),
}
_HEFS_MEDIAN_COLOR = (109, 109, 254)

def _hefs_close(c, t, tol):
    return all(abs(c[i] - t[i]) <= tol for i in range(3))

def _hefs_is_background(c):
    return any(_hefs_close(c, bg, 4) for bg in _HEFS_BG_COLORS)

def _hefs_is_gridline_gray(c):
    r, g, b = c
    return abs(r - g) <= 3 and abs(g - b) <= 3 and 160 <= r <= 235

def _hefs_is_flood_line(c):
    return any(_hefs_close(c, t, 20) for t in _HEFS_FLOOD_LINE_COLORS.values())

def _hefs_find_reference_line_colors(pixels, x0, x1, y0, y1):
    width = x1 - x0
    colors = []
    for y in range(y0, y1 + 1):
        row = pixels[y][x0:x1]
        best_color, best_run = None, 0
        i = 0
        while i < len(row):
            j = i
            while j < len(row) and _hefs_close(row[j], row[i], 10):
                j += 1
            if j - i > best_run:
                best_run, best_color = j - i, row[i]
            i = j
        if best_run > 0.5 * width and not _hefs_is_background(best_color) and not _hefs_is_gridline_gray(best_color):
            colors.append(best_color)
    return colors

def _hefs_is_band_color(c, exclude_colors=()):
    if _hefs_is_background(c) or _hefs_is_gridline_gray(c) or _hefs_is_flood_line(c):
        return False
    if any(_hefs_close(c, ec, 20) for ec in exclude_colors):
        return False
    r, g, b = c
    return (max(r, g, b) - min(r, g, b)) > 12

def _hefs_is_median_color(c):
    return _hefs_close(c, _HEFS_MEDIAN_COLOR, 25)

def _hefs_find_flood_line_rows(pixels, flood_categories):
    h = len(pixels)
    found = {}
    for name, color in _HEFS_FLOOD_LINE_COLORS.items():
        if name not in flood_categories:
            continue
        best_row, best_run = None, 0
        for y in range(h):
            run = cur = 0
            for c in pixels[y]:
                if _hefs_close(c, color, 15):
                    cur += 1; run = max(run, cur)
                else:
                    cur = 0
            if run > best_run:
                best_run, best_row = run, y
        if best_run > 200:
            found[name] = best_row
    return found

def _hefs_calibrate_y(pixels, flood_categories):
    rows = _hefs_find_flood_line_rows(pixels, flood_categories)
    if len(rows) < 2:
        raise HefsParseError(f'found only {len(rows)} flood-category reference lines, need >=2 to calibrate y-axis')
    pts = [(rows[n], flood_categories[n]) for n in rows]
    n = len(pts)
    mean_y = sum(y for y, v in pts) / n
    mean_v = sum(v for y, v in pts) / n
    num = sum((y - mean_y) * (v - mean_v) for y, v in pts)
    den = sum((y - mean_y) ** 2 for y, v in pts)
    if den == 0:
        raise HefsParseError('flood-category reference lines overlap in pixel space - bad calibration')
    slope = num / den
    intercept = mean_v - slope * mean_y
    px_per_ft = -1.0 / slope if slope != 0 else None
    if not px_per_ft or not (20 < abs(px_per_ft) < 300):
        raise HefsParseError(f'implausible y-axis scale ({px_per_ft} px/ft) - calibration likely wrong')
    for n_name, y in rows.items():
        fitted = slope * y + intercept
        if abs(fitted - flood_categories[n_name]) > 0.5:
            raise HefsParseError(f'reference line "{n_name}" off the fitted y-axis - calibration unreliable')

    def y_to_val(y):
        return slope * y + intercept
    return y_to_val

def _hefs_find_plot_y_bounds(pixels, x0, x1):
    h = len(pixels)
    width = x1 - x0
    gridline_rows = []
    for y in range(h):
        row = pixels[y][x0:x1]
        count = sum(1 for c in row if _hefs_is_gridline_gray(c))
        if count > 0.5 * width:
            gridline_rows.append(y)
    if len(gridline_rows) < 3:
        raise HefsParseError(f'found only {len(gridline_rows)} gridlines - cannot bound plot area reliably')
    pad = 50
    return max(0, min(gridline_rows) - pad), min(h - 1, max(gridline_rows) + pad)

def _hefs_calibrate_x(pixels, issued_time):
    w = len(pixels[0])
    for y in range(165, 185):
        row = pixels[y]
        labels = []
        for c in row:
            if _hefs_close(c, (237, 254, 254), 4): labels.append('O')
            elif _hefs_close(c, (240, 240, 240), 4): labels.append('G')
            elif _hefs_close(c, (255, 255, 255), 4): labels.append('W')
            else: labels.append('?')
        transitions = []
        prev = labels[0]
        for x in range(1, w):
            if labels[x] != prev and labels[x] != '?':
                transitions.append((x, prev, labels[x]))
                prev = labels[x]
        ow = [t for t in transitions if t[1] == 'O' and t[2] == 'W']
        wg = [t for t in transitions if t[1] == 'W' and t[2] == 'G']
        gw = [t for t in transitions if t[1] == 'G' and t[2] == 'W']
        o_positions = [x for x, lab in enumerate(labels) if lab == 'O']
        if ow and wg and gw and o_positions:
            x_plot_left = o_positions[0]
            x_issue = ow[0][0]
            x_day3 = wg[0][0]
            x_plot_right = next((t[0] for t in gw if t[0] > x_day3), None)
            if x_plot_right is None or not (x_plot_left < x_issue < x_day3 < x_plot_right):
                continue
            px_per_day = (x_day3 - x_issue) / 3.0
            if not (10 < px_per_day < 500):
                continue

            def x_to_date(x):
                return issued_time + datetime.timedelta(days=(x - x_issue) / px_per_day)
            return x_to_date, x_plot_left, x_plot_right
    raise HefsParseError('could not find Observed/Days1-3/Days4-10 background transitions to calibrate x-axis')

def hefs_fetch_flood_categories(lid, timeout=20):
    url = f'https://api.water.noaa.gov/nwps/v1/gauges/{lid}'
    req = urllib.request.Request(url, headers={'User-Agent': 'jesup-crest-model (research use)'})
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except Exception as e:
        raise HefsParseError(f'failed to fetch flood categories for {lid}: {e}')
    cats = data.get('flood', {}).get('categories', {})
    out = {}
    for name in ('major', 'moderate', 'minor', 'action'):
        stage = cats.get(name, {}).get('stage')
        if isinstance(stage, (int, float)) and stage > -9999:
            out[name] = float(stage)
    if len(out) < 2:
        raise HefsParseError(f'gauge {lid} has fewer than 2 usable flood-category stages')
    return out

def hefs_fetch_points(lid, flood_categories, issued_time, timeout=20):
    url = f'https://water.noaa.gov/resources/probabilistic/short_term/{lid}.shortrange.hefs.png'
    req = urllib.request.Request(url, headers={'User-Agent': 'jesup-crest-model (research use)'})
    try:
        data = urllib.request.urlopen(req, timeout=timeout).read()
    except Exception as e:
        raise HefsParseError(f'failed to fetch HEFS chart: {e}')

    w, h, px = _hefs_decode_png(data)
    if w < 500 or h < 400:
        raise HefsParseError(f'unexpected chart dimensions {w}x{h}')

    y_to_val = _hefs_calibrate_y(px, flood_categories)
    x_to_date, x0, x1 = _hefs_calibrate_x(px, issued_time)
    y0, y1 = _hefs_find_plot_y_bounds(px, x0, x1)
    ref_colors = _hefs_find_reference_line_colors(px, x0, x1, y0, y1)

    points = []
    for x in range(x0, x1, 3):
        d = x_to_date(x)
        if d < issued_time:
            continue
        band_ys = [y for y in range(y0, y1 + 1) if _hefs_is_band_color(px[y][x], ref_colors)]
        median_ys = [y for y in range(y0, y1 + 1) if _hefs_is_median_color(px[y][x])]
        if not band_ys:
            continue
        p95 = y_to_val(min(band_ys))
        p05 = y_to_val(max(band_ys))
        median = y_to_val(sum(median_ys) / len(median_ys)) if median_ys else (p95 + p05) / 2
        if not (p05 <= median <= p95 + 1e-6):
            continue
        points.append((d, round(p05, 3), round(median, 3), round(p95, 3)))

    if len(points) < 5:
        raise HefsParseError(f'only found {len(points)} forecast columns with band data - chart may be empty or miscalibrated')
    return points

def hefs_interp(points, target_dt):
    if not points:
        raise HefsParseError('no HEFS points to interpolate')
    if target_dt < points[0][0] or target_dt > points[-1][0]:
        raise HefsParseError(f'{target_dt} outside HEFS chart range [{points[0][0]}, {points[-1][0]}]')
    for (d0, p05_0, med_0, p95_0), (d1, p05_1, med_1, p95_1) in zip(points, points[1:]):
        if d0 <= target_dt <= d1:
            span = (d1 - d0).total_seconds()
            frac = 0.0 if span == 0 else (target_dt - d0).total_seconds() / span
            return (p05_0 + frac * (p05_1 - p05_0),
                    med_0 + frac * (med_1 - med_0),
                    p95_0 + frac * (p95_1 - p95_0))
    raise HefsParseError(f'could not interpolate {target_dt}')

def check_matches_reality(points, now_dt, live_value, max_slack=0.5):
    """Verbatim from hefs_parse.py's check_matches_reality - see that module for the full
    rationale. Sanity-checks a parsed HEFS series against a known-good LIVE reading (NAVD88 - same
    as the chart; see hefs_parse.py's module docstring for how that was confirmed): the chart's
    near-zero-lead region should be almost exactly today's live reading, so a
    live value far outside that (even with generous slack) means the chart was likely generated
    at a different time than the issued_time assumed for calibration - _calibrate_x has no way to
    catch that on its own, since it just trusts whatever issued_time it's given."""
    target = max(now_dt, points[0][0])
    p05, median, p95 = hefs_interp(points, target)
    lo, hi = p05 - max_slack, p95 + max_slack
    if not (lo <= live_value <= hi):
        raise HefsParseError(
            f'live reading ({live_value:.2f}) falls outside this HEFS chart\'s own near-term band '
            f'({p05:.2f}-{p95:.2f} ft, +/-{max_slack} ft slack) at {target.isoformat()} - the '
            f'chart was likely generated at a different time than assumed for calibration')

def _range_mismatch_note(hefs_pts, now_dt, live_value, gauge_label, fallback_msg):
    """A short, plain-English alternative to check_matches_reality's own ParseError text (which is
    a developer-facing diagnostic - band bounds, a target timestamp, a guess about calibration -
    not meant for an alert line). Recomputes the same comparison to say which direction the live
    reading falls outside NWS's own predicted range, for which gauge, and what the current reading
    actually is. Falls back to the original exception text if the mismatch wasn't really a range
    comparison (e.g. hefs_interp itself raised because `now_dt` fell outside the chart's range -
    a different failure mode this function can't meaningfully simplify)."""
    try:
        target = max(now_dt, hefs_pts[0][0])
        p05, median, p95 = hefs_interp(hefs_pts, target)
        direction = 'below' if live_value > p95 else 'above'  # the RANGE's position relative to
                                                                 # the current height, not the other
                                                                 # way around: if live > p95, the
                                                                 # whole predicted range sits below
                                                                 # the actual current height
        return (f'The entire NWS predicted range is {direction} the actual current height for '
                f'{gauge_label}. Current height is {live_value:.2f} ft')
    except HefsParseError:
        return fallback_msg

# ===========================================================================
# Personal 2.0 (predict_jesup_personal2.py + baked_personal2_coefficients.py + fetch_asos_6h.py,
# verbatim) - 6-hourly staged model, restored here now that a-Shell's "execute long" mode removes
# the time-limit reason flood_alert_standalone.py cut it out for. See that model's own docstring
# (predict_jesup_personal2.py) for the full validation/methodology story - not reproduced here.
# ===========================================================================
STEP = datetime.timedelta(hours=6)
MAX_HORIZON_STEPS = 32  # 8 days - truncated from 14 (56 steps); see predict_jesup_personal2.py
SURGE_LAG_STEPS = 20
TREND_LOOKBACK_STEPS = 4
TRAILING_STEPS = 56
QPF_HORIZON_STEPS = 31

def fetch_usgs_iv_6h(site, parm, days=20):
    """Uses the JSON (WaterML) output, not the legacy RDB format, specifically for its
    timestamps: RDB gives local time + a separate tz_cd column ('EST'/'EDT') that an earlier
    version of this fetch ignored, silently mixing local-time-keyed river data with UTC-keyed
    surge/rain data - up to a 5-hour misalignment against a 6-hour bin width. JSON's dateTime
    field embeds the UTC offset directly, parseable unambiguously with no lookup table."""
    start = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    url = f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd={parm}&startDT={start}&format=json'
    data = json.loads(fetch(url, timeout=60))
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

def fetch_surge_recent_6h(days=15):
    """Preliminary 6-min water_level (not the verified hourly_height product, which lags ~3
    weeks)."""
    end = datetime.date.today()
    start = end - datetime.timedelta(days=days)
    base = 'https://api.tidesandcurrents.noaa.gov/api/prod/datagetter'
    params_obs = (f'station={MAYPORT_SURGE_STATION}&product=water_level&datum=MLLW&time_zone=gmt'
                  f'&units=english&format=json&begin_date={start:%Y%m%d}&end_date={end:%Y%m%d}')
    params_pred = (f'station={MAYPORT_SURGE_STATION}&product=predictions&datum=MLLW&time_zone=gmt'
                   f'&units=english&format=json&begin_date={start:%Y%m%d}&end_date={end:%Y%m%d}&interval=h')
    obs = json.loads(fetch(f'{base}?{params_obs}', timeout=30)).get('data', [])
    pred = json.loads(fetch(f'{base}?{params_pred}', timeout=30)).get('predictions', [])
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

def fetch_station_6h_rain(station, start_date, end_date):
    """Verbatim from fetch_asos_6h.py. Dedup rule (verified against the known Hurricane Milton/
    Melbourne total): ASOS stations report p01i as a ROLLING accumulation over the preceding ~60
    minutes at each observation time, not an incremental delta - during active rain, extra SPECI
    reports fire between routine reports, each a growing partial look at the SAME hour's
    accumulation, so summing them overcounts. Correct dedup: take the MAX p01i within each
    calendar hour, then sum those de-duped hourly values into 6-hour bins."""
    url = (f'https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?station={station}&data=p01i'
           f'&year1={start_date.year}&month1={start_date.month}&day1={start_date.day}'
           f'&year2={end_date.year}&month2={end_date.month}&day2={end_date.day}'
           f'&tz=UTC&format=onlycomma&latlon=no&elev=no&missing=empty&trace=0.0001&direct=no'
           f'&report_type=3&report_type=4')
    for attempt in range(5):
        try:
            text = urllib.request.urlopen(url, timeout=60).read().decode()
            break
        except Exception as e:
            time.sleep(5 * (attempt + 1))
    else:
        raise RuntimeError(f'failed to fetch {station} after 5 attempts')

    hourly = {}
    for line in text.splitlines()[1:]:
        parts = line.split(',')
        if len(parts) != 3 or parts[2] == '':
            continue
        try:
            dt = datetime.datetime.strptime(parts[1], '%Y-%m-%d %H:%M')
            v = float(parts[2])
        except ValueError:
            continue
        hour_key = dt.replace(minute=0, second=0)
        hourly[hour_key] = max(hourly.get(hour_key, 0.0), v)

    sixhour = {}
    for hk, v in hourly.items():
        bin6 = hk.replace(hour=(hk.hour // 6) * 6)
        sixhour[bin6] = sixhour.get(bin6, 0.0) + v
    return sixhour

def fetch_rain_recent_6h(station, days=20):
    """Live trailing ASOS rain, deduped to 6-hour bins."""
    start = datetime.date.today() - datetime.timedelta(days=days)
    end = datetime.date.today()
    return fetch_station_6h_rain(station, start, end)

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
    """Largest 24-hour (4 consecutive 6h bins) rainfall total within the next k steps - burst
    magnitude correlates with forecast error even more strongly than total future rain (validated
    across ~27,000 ordinary 6-hourly periods, not just named storms)."""
    vals = [series.get(dt + i * STEP) for i in range(1, k + 1)]
    vals = [v for v in vals if v is not None]
    if len(vals) < 4:
        return 0.0
    best = 0.0
    for i in range(len(vals) - 3):
        best = max(best, sum(vals[i:i+4]))
    return best

# LATE-WINDOW RAIN - targets Nicole's documented failure mode: a burst arriving in the very last
# day of the window, which the basin hasn't had time to respond to yet (burst_b/burst_l above find
# the worst 24h window ANYWHERE in the horizon and can't tell early-with-response-time from
# late-with-none). Must match predict_jesup_personal2.py's LATE_WINDOW_STEPS exactly - the baked
# coefficients above were fit against this exact feature.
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

# Matches backtest_personal2.py's surge_blend/surge_lagged_feature exactly - must stay identical
# to the training-side version or the baked beta[2] coefficient is applied to a differently-
# computed feature. Clamped so the lookup never reaches for a Mayport reading between issue time
# and target time (unknowable at real forecast time - see predict_jesup_personal2.py's "day-5
# bump" writeup for the full story of why this clamp exists).
SURGE_RAMP_START, SURGE_RAMP_END = 12, 28
SURGE_SMOOTH_HALFWIDTH = 2
SURGE_CENTER_FLOOR = -(SURGE_LAG_STEPS - SURGE_RAMP_START)  # -8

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
# data).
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

# ---------------------------------------------------------------------------
# Baked coefficients (baked_personal2_coefficients.py, verbatim) - two full sets per k
# (_STORM/_ORDINARY), picked once per issue time by is_storm_regime() above and held fixed for
# the whole trajectory (a forecaster decides "today looks stormy," not "stormy for day 3 but not
# day 5" - see predict_jesup_personal2.py's "regime-switching hybrid" writeup).
# ---------------------------------------------------------------------------
WEK_BETA_STORM = {
    1: [-11.950551678881768, 0.8911571233151477, 0.3613144989726667, 16.463061081013066, 115.4929128129719],
    2: [-18.669357620671732, 0.8902882136073679, 0.3759719085156382, 15.484299458540733, 139.01546994654728],
    3: [-21.352165373213623, 0.9032189720251235, 0.41179199402708644, 12.022492617398747, 142.5994751240757],
    4: [-22.111531562309708, 0.901334572719895, 0.47087717678489005, 10.425041545322927, 141.06900288643126],
    5: [-21.17498857909095, 0.8959734324975972, 0.5278081410656766, 9.070384428613398, 138.58319206326004],
    6: [-19.565348360054713, 0.8837801460317896, 0.5739026585350198, 8.42369016160287, 136.6179189491026],
    7: [-17.724404638070155, 0.8721811901401322, 0.607768733354779, 7.548001634906049, 135.34651321833576],
    8: [-15.473761369410113, 0.859818449596037, 0.6323323683599341, 6.650598225489862, 134.13836436783703],
    9: [-12.857326725053099, 0.8468826176199677, 0.6596161258288704, 5.802224209122304, 132.76778696938047],
    10: [-9.731376198575617, 0.8318497407185346, 0.6668231608909071, 5.006700917757472, 131.6929485701243],
    11: [-6.531886995917603, 0.8153014922237427, 0.658514924597918, 4.299677115672108, 130.810865422937],
    12: [-3.139547788486425, 0.7980449041807636, 0.6388049068183496, 3.638861267287215, 129.85965078353817],
    13: [0.14352974190910572, 0.781314305386632, 0.6193539434187413, 2.9770372831363154, 128.74226450669596],
    14: [3.3609690664704885, 0.7651835432341458, 0.5907000776353235, 2.219254689460464, 127.64379161246454],
    15: [6.471735308821053, 0.7493437553688811, 0.5599536087596007, 1.471477909857855, 126.5503087891035],
    16: [9.77592054492493, 0.7340178675300943, 0.5266524340718938, 0.6805207882293356, 125.35870455914575],
    17: [13.022445312911941, 0.7192991476611725, 0.4985835204390453, -0.10130659752977955, 124.07062455195624],
    18: [16.09074874680323, 0.704795921912522, 0.4728427151712699, -0.8327120178666814, 122.83186724092695],
    19: [19.10423596956275, 0.6903765893528002, 0.44988545946123415, -1.5128355909678142, 121.6206177517325],
    20: [22.364000535563036, 0.6749612635193347, 0.42573081044654926, -2.0464093693399263, 120.33886655667277],
    21: [25.587130794556288, 0.6603690587153548, 0.39661532289845525, -2.6620184784021514, 119.11794013327255],
    22: [28.710388635907975, 0.6461565165078261, 0.37080298716793536, -3.252879791255312, 117.90872168062657],
    23: [31.736101814926087, 0.6323226644158128, 0.34638609910651685, -3.827520391415211, 116.74416296668271],
    24: [34.72972690146503, 0.6188806412473826, 0.32383404234126223, -4.3720815708394625, 115.56303295708247],
    25: [37.808186406361074, 0.6051017353289208, 0.3020385649751153, -4.809067588797715, 114.32341025006363],
    26: [40.65767601651987, 0.5924174040963469, 0.28109035219928635, -5.305647444853923, 113.13858157251936],
    27: [43.40013963101728, 0.5803515013381122, 0.26111681469098813, -5.816394417790081, 112.00592264204543],
    28: [46.0329790516314, 0.568754481470129, 0.24235396787058106, -6.321233683487234, 110.90063422534455],
    29: [48.60455007937162, 0.5572368003016579, 0.22457495983051912, -6.771750472484953, 109.78347284168282],
    30: [50.98715669066269, 0.5462384508054576, 0.20896321283912533, -7.224362080371257, 108.7129235886875],
    31: [53.26181107138041, 0.5354481763090699, 0.194419100003432, -7.646700371215299, 107.67745951112946],
    32: [57.31420629871536, 0.5239786704557425, 0.18313512683666466, -8.06245778655673, 108.18719370009374],
}

SURGE_BETA_H_STORM = {
    1: [-0.004332372489602844, 0.028951560319306627, 0.0],
    2: [-0.00860415829713294, 0.08589084427606417, 0.0],
    3: [-0.009188112493162426, 0.1503269351430489, 0.0],
    4: [-0.006823443433108298, 0.21798340032018673, 0.0],
    5: [-0.0019346274891498816, 0.28198380429879694, 0.0],
    6: [0.0034147737830299008, 0.3431232896421846, 0.0],
    7: [0.009599416430826901, 0.3986184546658243, 0.0],
    8: [0.01639346630992336, 0.44886767452783893, 0.0],
    9: [0.024124129388472693, 0.493092107732464, 0.0],
    10: [0.0324986936981799, 0.5324245359481659, 0.0],
    11: [0.04175620594202442, 0.5667630164790511, 0.0],
    12: [0.05155062758591761, 0.5968515319029876, 0.0],
    13: [0.08347067658822886, 0.7033284066496351, -2.7188419084304596],
    14: [0.09587325491105686, 0.7335204191561697, -1.4898217180813351],
    15: [0.1087981268459196, 0.7584514691369884, -1.0702401640120536],
    16: [0.12208519486275048, 0.7787302460253994, -0.8548939921283368],
    17: [0.13560950259431925, 0.7944645565009762, -0.7198794135770339],
    18: [0.1489704703329862, 0.8068934716660819, -0.6262644489869793],
    19: [0.1623023195381643, 0.8152840372800215, -0.5529213726160666],
    20: [0.17543407609109068, 0.8209513037799981, -0.49589758358520625],
    21: [0.18848834113416332, 0.8237301981695616, -0.4497477665248063],
    22: [0.2014891314075464, 0.8226809650366615, -0.409331832439329],
    23: [0.21453156294937475, 0.8180304775139051, -0.37458710599735073],
    24: [0.22757916048476284, 0.8100502582071355, -0.3439236873672959],
    25: [0.24034196050554585, 0.7995944811695337, -0.3188119671241599],
    26: [0.25335809920434604, 0.7804322713833254, -0.29210895158152833],
    27: [0.26500623541603363, 0.7632029307166899, -0.27146854415471233],
    28: [0.27660431807913755, 0.7391621144748846, -0.24887027309700185],
    29: [0.2856578322626201, 0.724730784733336, -0.24920336263533518],
    30: [0.29427585850056764, 0.7051135273325778, -0.245380284515373],
    31: [0.3023524264944708, 0.6861121696923146, -0.24120483310129406],
    32: [0.3097489327122297, 0.6662361372478481, -0.2349257837677719],
}

SURGE_BETA_M_STORM = {
    1: [-0.00517575037277752, 0.025334534822248057, 0.0],
    2: [-0.010415962198357722, 0.062240777705635054, 0.0],
    3: [-0.015085685765376488, 0.10356441133360154, 0.0],
    4: [-0.018368638783245066, 0.1449716049084809, 0.0],
    5: [-0.020774266007239063, 0.18628211112336684, 0.0],
    6: [-0.022373862933137825, 0.22484566058606534, 0.0],
    7: [-0.022956517170010626, 0.25969613565019395, 0.0],
    8: [-0.02227366180979111, 0.29018076366119233, 0.0],
    9: [-0.021307573000488494, 0.31806990879828245, 0.0],
    10: [-0.019796913706035882, 0.34329984405830966, 0.0],
    11: [-0.017469488024570823, 0.36605309723483404, 0.0],
    12: [-0.014294126656287251, 0.38629248490631246, 0.0],
    13: [0.004491136916327493, 0.4601859286667246, -1.942495780051232],
    14: [0.009174753417127944, 0.4811649807435452, -1.0461901003625393],
    15: [0.014462219489623278, 0.499396682736402, -0.7427485513223121],
    16: [0.020157690931268516, 0.5155288006910095, -0.5871706675713804],
    17: [0.026005441330079676, 0.5290528812476541, -0.4913125919001862],
    18: [0.031816927393832725, 0.5415531596324932, -0.42626119052670874],
    19: [0.03800611903582164, 0.5505712509481511, -0.37545850708649753],
    20: [0.04423169141119405, 0.5589845968850512, -0.3371723087970875],
    21: [0.05062986409966003, 0.5659370158558152, -0.3084470920059058],
    22: [0.05718280173986105, 0.5732904007542432, -0.28819947841460725],
    23: [0.06418998807153548, 0.5795559271863533, -0.2728765142778772],
    24: [0.0712692695447934, 0.5870449149077199, -0.2629499415094498],
    25: [0.07850919070931092, 0.5941546488190271, -0.2562968930366285],
    26: [0.08561701622394557, 0.6023672714341255, -0.25210422427336443],
    27: [0.09285617382497617, 0.6093125268708899, -0.24807101292036193],
    28: [0.09992637981979438, 0.6162007323456793, -0.24458439212822938],
    29: [0.10702109001624688, 0.6220574545136024, -0.25651699454815974],
    30: [0.11428492935975834, 0.6263761720718914, -0.26776113522341594],
    31: [0.12206027570135188, 0.627462260469757, -0.27742914097879134],
    32: [0.1299553083656368, 0.6271010328185472, -0.2864123463306488],
}

HARNEY_BETA_STORM = {
    1: [-0.0007897246716466158, 0.9994828622372037, 0.20658313966533992, 0.0004049532449222483, 0.02202161912552491, 0.0012879978653642544, 0.07296722993787019, -1.3684123201047222e-05, 0.19274545345378355, 0.0, 0.0, -2.530088571295726e-16, -8.881784197001252e-16],
    2: [-0.006374655173796917, 0.9985905344772489, 0.3603517008169244, 0.0017151084266691038, 0.017031191279148875, 0.003188773290314811, 0.12820487155035726, -2.9583742056712197e-05, 0.18743251231424585, 0.0, 0.0, -2.265759697419022e-17, 7.105427357601002e-15],
    3: [-0.013973536362102773, 0.9975869398347567, 0.5030442883509754, 0.0030982739925263887, 0.01995443566608666, 0.0029679022301090066, 0.15715766307881396, -2.7160063351369842e-05, 0.14699932598881996, 0.0, 0.0, -1.3949731457094536e-14, 0.0],
    4: [-0.01625048848822184, 0.9966330702715951, 0.6558313203573717, 0.005293499436178049, 0.19625110139170956, 0.004207992440017105, 0.12632253879443028, -5.679068186070305e-05, 0.11737696800474437, -0.17299032770735248, 0.03431133439112279, 0.0, 0.0],
    5: [-0.024864470794724043, 0.9951513568878633, 0.7511380718223375, 0.0063997015318068865, 0.19301647213652381, 0.0035335959407226656, 0.20621776727940186, -3.9371228360002904e-05, 0.0878973520103822, -0.11812031970548846, 0.05095687835448674, -0.06230015973938347, -0.09710136491842424],
    6: [-0.035093644683378666, 0.9936549655114044, 0.845013838275755, 0.008396301962718067, 0.025733233924326845, 0.0030796173953371126, 0.20892877415258101, -3.354741023495435e-05, 0.08849302258880043, 0.07671938187836505, 0.030505572650664965, -0.08715164921243673, -0.07041228434037132],
    7: [-0.04479167542199227, 0.992527368786585, 0.936231046362162, 0.01040451113182667, 0.03598110862887495, 0.002894953480798771, 0.22828705477697087, -3.563007107487066e-05, 0.09282771751157215, 0.059191194098114484, 0.014881136127797026, -0.08965329823855445, -0.07066737040563076],
    8: [-0.054076186874921356, 0.9914148252833791, 1.0211220714817395, 0.011904761288902554, 0.07534762019119526, 0.003181651025432574, 0.22716856479714953, -3.903856383335506e-05, 0.09641172253830935, 0.014373278343993434, 0.0253005798678918, -0.10055718239150269, -0.0788489621345536],
    9: [-0.06355295525607207, 0.9900763026674984, 1.1018101311120556, 0.013566414141760776, 0.08444598291057906, 0.0036179827428059284, 0.22190218318423194, -4.65728850605474e-05, 0.10197514763463784, 0.004683277633888358, 0.04031365483310065, -0.10738560285283885, -0.08900327937558866],
    10: [-0.07344924781825339, 0.9885605815639888, 1.1740960391327777, 0.015429353542892035, 0.08418888983691, 0.003965741451909432, 0.2176036500433176, -5.437053227734866e-05, 0.10594171925747267, 0.005761768649885188, 0.05571470267155817, -0.11137147943979692, -0.10144227280945191],
    11: [-0.08446307355054725, 0.9869134270686718, 1.2367650078285362, 0.017236554479188638, 0.08614042246243578, 0.00447162665949676, 0.21751332526907244, -6.195366085566699e-05, 0.11222516784597888, 0.0029734220378335313, 0.06747071532742778, -0.11103478975835795, -0.11720824417661133],
    12: [-0.09534878166923512, 0.9852832522665608, 1.2947382613330098, 0.018870596603437175, 0.09203985222514183, 0.005352948969851492, 0.21538655349330046, -7.337732915414284e-05, 0.11710847325513246, -0.002944562773398038, 0.0807906611605032, -0.1122559783167274, -0.13248242070817942],
    13: [-0.10973062816946597, 0.9837839354718538, 1.340128077501738, 0.02054826839833796, 0.09376392244820153, 0.006745760666468294, 0.21124453340724691, -8.277964720360728e-05, 0.12915791537496205, -0.002862490014231653, 0.09373803747615211, -0.11488901715657106, -0.14394658681828756],
    14: [-0.12219315966343175, 0.9819688523667837, 1.3811910701348775, 0.022344622852828542, 0.09137455987615029, 0.007400475325337687, 0.21168869385745012, -9.071499976555719e-05, 0.1352083121085131, 0.004146477076152358, 0.10101233013413553, -0.11994348610244132, -0.15340905868244137],
    15: [-0.13606373933880772, 0.9803237628693234, 1.413821442418618, 0.024014867040867756, 0.08717838556837645, 0.007945810705388016, 0.21743144787108615, -9.69861737776725e-05, 0.14197748600579213, 0.014015919551400635, 0.10135122721749817, -0.1268391264956312, -0.16110251179255236],
    16: [-0.15046142841223065, 0.9786982883323292, 1.4428733708362573, 0.025521933832581327, 0.08499146952042455, 0.00847406512954849, 0.22187313093867356, -9.909731596146468e-05, 0.14564520772902306, 0.021070226014996224, 0.10221500010400394, -0.13197955157808655, -0.16789351484098058],
    17: [-0.16495617562467485, 0.976885098761234, 1.467632757397858, 0.0270550559710893, 0.086169182579725, 0.009294304205071515, 0.22120980351712705, -0.00010141008160079432, 0.14953182883377406, 0.023451008213986754, 0.10842888212127048, -0.1367045584771938, -0.17258611034453042],
    18: [-0.18043306567124373, 0.9749814190754958, 1.4859356207919057, 0.028431896276885936, 0.0869914042530596, 0.009929179031096209, 0.22114615076049166, -9.750260628114831e-05, 0.15315534085422444, 0.02627534562783347, 0.11290231289202798, -0.14132052828708885, -0.17674499449164177],
    19: [-0.19765674769670624, 0.9733088773596466, 1.5018511988199368, 0.029660079391786418, 0.08550084209696274, 0.010426424257524203, 0.2259936904732879, -9.212394909639189e-05, 0.15840447654264855, 0.03284957914949575, 0.11044024803313077, -0.14561437836478708, -0.18095371997450924],
    20: [-0.2152905300471646, 0.9714386839118808, 1.5170041385605957, 0.03074296372341973, 0.08639460062656926, 0.010331297075041814, 0.2288847618006836, -7.338726143383357e-05, 0.16212946293363462, 0.03607943969960546, 0.10822542583911907, -0.15110041871737304, -0.18681536539824453],
    21: [-0.23148599145728208, 0.9696517529017865, 1.5453826827692716, 0.03172853781583422, 0.08914804789462603, 0.010077240411415979, 0.2278103172907711, -5.676885269789212e-05, 0.16385251100367898, 0.03661980724710841, 0.11059088542377267, -0.15924124017804492, -0.19016570855064474],
    22: [-0.2467315978176306, 0.9679263066518468, 1.6014359014699018, 0.032333534589587695, 0.09065061290981816, 0.00907885368819689, 0.22716309003750992, -3.537603905031493e-05, 0.1645610808801683, 0.03965551699881954, 0.11065621064119778, -0.16702508763383395, -0.1932245172212945],
    23: [-0.26124186198191013, 0.966414587620477, 1.6799348961066012, 0.03270708277411308, 0.09288439943099235, 0.007308502682944893, 0.22722375546097878, -9.777234683063178e-06, 0.16324752874855736, 0.04105779391867169, 0.10912394019445136, -0.1734022861255831, -0.19701217349305142],
    24: [-0.2732667432624855, 0.965670541639405, 1.7829861357752546, 0.032836039214434, 0.09652303716643217, 0.005993690612669354, 0.230991294748854, -1.9778270787129454e-05, 0.1667153254578225, 0.04009515720451643, 0.10692575359680828, -0.17840667440840807, -0.19709151748102505],
    25: [-0.2874442419781662, 0.9642652257389476, 1.875759633580333, 0.03324709738801016, 0.09810323628592216, 0.0040149125412889414, 0.23077602823364776, 2.8899512658558963e-06, 0.16517568572129954, 0.04105300228651464, 0.1055950348011619, -0.18078563524234098, -0.19536174638925902],
    26: [-0.3006365219047997, 0.9631208053034117, 1.9431384721321368, 0.034114896455077696, 0.09793461931786836, 0.0032362998574812264, 0.23500620520602955, -1.0979187420987975e-05, 0.17020635378566903, 0.044222843823531394, 0.10394324663631059, -0.18334243907545247, -0.19182076356916858],
    27: [-0.3121844404595606, 0.9618668703690554, 2.0021102637319093, 0.03570660529008294, 0.10022809637756525, 0.0017830604886073854, 0.2378946667037255, -2.4721817671053346e-05, 0.17046078010662472, 0.04118851748867724, 0.10617312830553222, -0.17722572446514676, -0.19480598079927866],
    28: [-0.32742979236139713, 0.9598457189108283, 2.0273682593730724, 0.03690449208539088, 0.10508068299406984, 0.000696811686839772, 0.23635883173823918, -1.1626946717413092e-05, 0.1739455801429415, 0.035093034268836365, 0.10965272302994845, -0.16914678318701767, -0.2025107946807485],
    29: [-0.3423690480402952, 0.9571034782270308, 2.0261661463644365, 0.03668387844975982, 0.11082516843482684, 0.00042806963283095983, 0.22800878554044596, 3.3723329316658526e-05, 0.17431097012176455, 0.029597605678611465, 0.11518201333066037, -0.16908573281853373, -0.20610323710064016],
    30: [-0.35329145296664677, 0.9546279604904314, 2.041233102592395, 0.03588435309502695, 0.1188437560061909, 0.0005224407831699422, 0.21968861573307114, 5.96632152095864e-05, 0.1748950993632099, 0.020857076836451008, 0.122484110838982, -0.17013507662092286, -0.20795481577777147],
    31: [-0.36365193054617817, 0.952218141713527, 2.0571534895147434, 0.03536228284870227, 0.12706862371479577, 0.0003180006370994417, 0.2121614042727465, 8.319591488477226e-05, 0.17467498211537075, 0.010739844938070446, 0.12963121616670553, -0.1680655497152464, -0.21147342750427592],
    32: [-0.36989465631750507, 0.9495969858428183, 2.072993550493938, 0.03523853826197917, 0.13925264891530995, -9.744165903238398e-05, 0.20296027395724933, 0.00010688043055539653, 0.17125431695935098, -0.0008862906168367046, 0.14031313730688294, -0.16290386610833701, -0.16823478532825512],
}

MONROE_BETA_STORM = {
    1: [-0.004076188367954377, 0.9979228820234689, 0.15093870583077862, 0.0006046966416211027, 0.005326307576775046, 0.0005342583858507868, 0.0782065559734668, 1.1343028741341368e-05, 0.3956678808851354, 0.0, 0.0, 4.440892098500626e-16, 0.0],
    2: [-0.009827475130768792, 0.9955817000516702, 0.2574314898388042, 0.001840799090029677, -0.00032176079711387353, 0.0006066937354248399, 0.10827618480029677, 2.180031238496986e-05, 0.32230001593806484, 0.0, 0.0, 0.0, 0.0],
    3: [-0.015325543316304802, 0.9932221279028403, 0.33818099316710987, 0.003523583533562366, -0.0031751286801173827, 0.0010956579974616633, 0.1246417060408781, 2.214915747777981e-05, 0.2964503451803714, 0.0, 0.0, -2.633007991018589e-16, -2.633007991018589e-16],
    4: [-0.021408807877599894, 0.9897676811547786, 0.38915532843892264, 0.0054073080585840625, 0.011525877034204763, 0.0022837390403764794, 0.0760825410002466, 2.686997664441511e-05, 0.29120530790633486, -0.014487949138956223, 0.05914394598956345, 0.0, 0.0],
    5: [-0.030780987463681, 0.9849665337956625, 0.3783150562219929, 0.006580007997157727, 0.019165875251675957, 0.0027557349002412645, 0.13871776724627743, 5.594330638259122e-05, 0.31297345168397755, 0.03213669258909598, 0.055777860269829185, -0.05780158243412292, -0.06901617143838068],
    6: [-0.038730177361577814, 0.9808430835124178, 0.3920473012295858, 0.007947310847383874, 0.00415704383929498, 0.0033459450322499973, 0.1442649360063487, 7.31015974034033e-05, 0.3242759405159213, 0.028902721038621567, 0.03639346116319064, -0.03819948742173482, -0.06050220753563568],
    7: [-0.04775756440389668, 0.9768589469359458, 0.39918324666440863, 0.008977878479005186, 0.0037208712337345054, 0.0035713906327833446, 0.16159599043070874, 9.622959765918811e-05, 0.33371368321893946, 0.01914439884826193, 0.020044416880697677, -0.02433751446746741, -0.07074524301554953],
    8: [-0.05672020693118723, 0.9734267052588005, 0.4160610997880736, 0.009654116550597738, 0.013925248690209776, 0.004199575545252881, 0.16579648623301596, 0.00011713101377660442, 0.33559537467918804, 0.007237850677596289, 0.011565683312202904, -0.023096277191493347, -0.07267723236454678],
    9: [-0.06548821879870054, 0.9698595346912884, 0.43382447688486486, 0.010242086597660351, 0.01701287301262425, 0.005111108828270366, 0.1601369281161478, 0.00013542396882500578, 0.34057235917966366, 0.005790333767202845, 0.013943948627593586, -0.025717926889440697, -0.07157472432971479],
    10: [-0.07468310585899544, 0.9664343832674751, 0.45241302765644076, 0.010795139402151339, 0.01903925640950143, 0.005780519328279604, 0.15534311727177968, 0.00015606679454382, 0.341725167316998, 0.004765970982454584, 0.01762613438140333, -0.02731089321225142, -0.07265588212231891],
    11: [-0.08444945945699743, 0.9630696155771199, 0.47038435015810076, 0.011190117205466765, 0.020632965987052297, 0.006272743827040501, 0.15418525229474886, 0.0001805903716314143, 0.34121512718692776, 0.00363893187614657, 0.018297839113867127, -0.02720603363468404, -0.07593362573521954],
    12: [-0.09386466095513732, 0.9597674900475793, 0.4974031836238939, 0.011728107853458979, 0.026719651141725483, 0.00679457404126093, 0.13979223255451778, 0.00020439362724205133, 0.33689754724683296, -0.002169046158351187, 0.03360115091065346, -0.028913433216308376, -0.0786135066244936],
    13: [-0.11106980286318102, 0.958435314329105, 0.5071110870793689, 0.012170097673431874, 0.028176112301062144, 0.0079773183387254, 0.13062709274333248, 0.00024022398477758337, 0.33757614730335994, -0.002276116963488811, 0.040450868579679264, -0.03163191447064345, -0.0796813607763684],
    14: [-0.12332699312092014, 0.9550231599475034, 0.5187559109314483, 0.012791864284759808, 0.02836199281203388, 0.00818850153625936, 0.12595478572997792, 0.0002752863071252902, 0.33647448402940916, -0.0006994521112459115, 0.044402311958216485, -0.033823080757432386, -0.08256800317267282],
    15: [-0.1367033516540185, 0.9517486280221701, 0.5250375034548772, 0.013383812779377658, 0.02606939652679969, 0.008333889133849208, 0.12580462887578503, 0.00031393605903225105, 0.33523468376072096, 0.004149635431566309, 0.04290278506051935, -0.036019219313920076, -0.08529475885988648],
    16: [-0.15017157873291948, 0.9484977469381152, 0.5360099551244192, 0.014167161130233358, 0.025500409674157225, 0.008455671624097655, 0.1203908291754535, 0.0003526390862394767, 0.33288842561874993, 0.006990711145887771, 0.047078276558872464, -0.039500515266656655, -0.08643436385942255],
    17: [-0.16411803371924893, 0.9453561763099358, 0.5469528452510363, 0.014918639672267187, 0.023995556806379097, 0.008503269702255652, 0.11581073052021017, 0.0003926863775305028, 0.32990825181492955, 0.011148048827352305, 0.05033398777850315, -0.042553737463121265, -0.08755941191269824],
    18: [-0.1786656491060179, 0.9422021671414259, 0.5547353021264407, 0.01568702327592655, 0.022214019622023122, 0.008465036299043273, 0.11212156594957631, 0.00043556369805047206, 0.32737589615218027, 0.015571371673875178, 0.05258928081977762, -0.04512097181575954, -0.08975981047688865],
    19: [-0.1934713546085053, 0.9393089998796265, 0.563937634750586, 0.0163812166613935, 0.019342040073274624, 0.008376879166296817, 0.11132382063395424, 0.00047880918136943874, 0.32363376161025387, 0.021615217532021613, 0.051496837988537575, -0.04936166407386391, -0.09177832533883828],
    20: [-0.20761790313188938, 0.9361577532078725, 0.5777672370237327, 0.017285648366654076, 0.01980930757958716, 0.008108691179247516, 0.10575041703578772, 0.000523297602641623, 0.31990232930099344, 0.02273409837361169, 0.056439764929700764, -0.05249521902394287, -0.0963461528955185],
    21: [-0.22233503730886378, 0.9331755170935933, 0.5962247992979659, 0.018194861101173018, 0.018999829484494815, 0.0076787221423269165, 0.10048645215793715, 0.0005708855885463984, 0.31539993113360176, 0.026030829203368792, 0.06012531691353679, -0.05761539275559213, -0.09859788379748351],
    22: [-0.2380266398803814, 0.9303447779715127, 0.6123428354262176, 0.01909742417316691, 0.016940300649956292, 0.00730435317167899, 0.0971244308697214, 0.0006188926107295795, 0.31275587061987375, 0.031215363684886303, 0.061228752797951994, -0.06154422295425227, -0.10009101923498955],
    23: [-0.2540303458394086, 0.9275328698586601, 0.6287073172343594, 0.01999734360031823, 0.014683207667762408, 0.006875507111527705, 0.09435762088731343, 0.0006698731771326911, 0.3090553821889527, 0.03640826681525415, 0.061555371680313845, -0.0647584354771358, -0.10289583733475585],
    24: [-0.27119666946684545, 0.9246584826157845, 0.6369010064493013, 0.020903304944255467, 0.013180885772982447, 0.006759616435317231, 0.09129751906741776, 0.0007214130552746946, 0.3081965628245894, 0.040383235898975293, 0.061920215036461716, -0.06558304378283442, -0.1040513098297748],
    25: [-0.2888598187102334, 0.9215219014379584, 0.6425550904895355, 0.021923693376755937, 0.01432981746114574, 0.006438415250992665, 0.08526821275105333, 0.0007781594701908288, 0.30543902101700293, 0.039474264378152386, 0.06650417102588552, -0.057239232197563744, -0.11197769091558545],
    26: [-0.30714233347432524, 0.9184142295112557, 0.6469569812814778, 0.0230046232170963, 0.01501166639809204, 0.0060601297533615095, 0.07975655742665855, 0.0008372705250702067, 0.3040581415567891, 0.03943919148071036, 0.06993609348840424, -0.048653624876133686, -0.12075632423090074],
    27: [-0.32441697427699684, 0.9154971009719596, 0.6604180771546084, 0.02420737519629601, 0.018866752306971254, 0.005543109374539979, 0.07276223552359849, 0.0008944148698636729, 0.2984783885580188, 0.03367650311883725, 0.07611859523496277, -0.03621778403246792, -0.13238456386015834],
    28: [-0.3416723908665358, 0.9126645272040869, 0.6762826979385398, 0.025261490700133015, 0.02178299439304325, 0.00501858815322089, 0.06672250841711382, 0.0009520195406442605, 0.2939419192382778, 0.0299444457992454, 0.08064495453532146, -0.02752016299485406, -0.14185241679043414],
    29: [-0.3578446091208311, 0.9100033653351377, 0.6986482859673218, 0.02623406925111478, 0.023249378950178288, 0.004655305471847289, 0.060525230041152095, 0.0010065077987886513, 0.2877820528130973, 0.02978157752987009, 0.0849935160705516, -0.02938456994480125, -0.1452717617217238],
    30: [-0.3741758913908594, 0.9074031777725504, 0.7200185247946407, 0.0271804599235304, 0.024083344479225558, 0.004415760598292147, 0.05471874394330199, 0.0010602102357007022, 0.28311657718345984, 0.030818257020115133, 0.08868963852587532, -0.03299024876293023, -0.14651439760560875],
    31: [-0.3898160565716254, 0.9050005213857928, 0.7465157331592615, 0.02818759037600486, 0.025240917834585312, 0.004101692250403016, 0.04867149245125835, 0.0011111201679889127, 0.2764824226434122, 0.03168838454126733, 0.09294900605941274, -0.038500457115167364, -0.14618027994275976],
    32: [-0.40520259032636413, 0.9021812740527619, 0.767872387105808, 0.02918466403782423, 0.03044988527219894, 0.0037366575177281906, 0.040880737368731115, 0.0011657928330139878, 0.26833545166455847, 0.02666257689706064, 0.09899246033880271, -0.031497868707845364, -0.1211801684705854],
}

WEK_BETA_ORDINARY = {
    1: [2.050679895064345, 0.9874479581533211, 0.12752797012798217, 0.3667343176124257, 25.047969613742275],
    2: [3.750302023987723, 0.9752644058934564, 0.20660810879893024, 0.2832026070231789, 40.202058437620856],
    3: [5.453798675283439, 0.9627961737025612, 0.26899708581577864, 0.046439618263364624, 48.8975835665687],
    4: [7.280816024475705, 0.9495770504717235, 0.32058188943906374, -0.2286051546027963, 54.535803384055114],
    5: [9.313324582121167, 0.935650786929496, 0.36387260718962233, -0.5121092692588762, 58.00039371352864],
    6: [11.427530042860027, 0.9213267575237925, 0.3992992284122545, -0.8181892651155769, 60.67241647416986],
    7: [13.606275714833714, 0.9066870500278515, 0.42691941242240017, -1.1587527468799148, 62.95266592657583],
    8: [15.79872284969197, 0.8919119962571177, 0.4477974080512292, -1.5229999387585922, 64.9311728512838],
    9: [18.05006019250418, 0.8770797352112313, 0.46273659074080237, -1.9010807630715671, 66.41152602388378],
    10: [20.32360604015863, 0.862162735031633, 0.4722683313974445, -2.2844453333703036, 67.6317535666243],
    11: [22.563603865106668, 0.8473401483667025, 0.47708255240252023, -2.6839671208422264, 68.71269642586162],
    12: [24.79270494935274, 0.8326068188554782, 0.4779227089184861, -3.07373202595656, 69.5528614912284],
    13: [27.09478616131179, 0.8178429434917768, 0.47746246220204464, -3.443181084077108, 70.0212056775057],
    14: [29.404158208825223, 0.8030524305095915, 0.4755482093872063, -3.797268749485921, 70.35929870030328],
    15: [31.690710119615474, 0.7884151275729567, 0.47128643258638725, -4.145755719686072, 70.58839530834692],
    16: [33.92541513081147, 0.7740507655614771, 0.46710747027879745, -4.495213229511184, 70.7528496934401],
    17: [36.20961981011102, 0.7596829811754451, 0.4611998720368761, -4.81493424744593, 70.71313899014103],
    18: [38.45718412910312, 0.7454835370223736, 0.45305932622576905, -5.12518613533933, 70.61896123284129],
    19: [40.64522047889947, 0.7315303540372506, 0.44420939578979857, -5.424445060341041, 70.4898172470979],
    20: [42.79605064097209, 0.7178238129719096, 0.432765733478795, -5.709252579926316, 70.28735305091027],
    21: [44.91058783537215, 0.7044719122344794, 0.4200782385951039, -5.9964726516623745, 70.01717664068038],
    22: [46.981316553033196, 0.6913187478287997, 0.4066998645332126, -6.265550540482494, 69.71043413317258],
    23: [48.97171015047418, 0.6785677876708226, 0.39209349432463075, -6.5342090476737225, 69.38782473100717],
    24: [50.903366911591014, 0.6661876204309489, 0.37692379132429077, -6.790675433618398, 69.00859334673244],
    25: [52.816135789960036, 0.6541670656562395, 0.3613069549516988, -7.034868162286377, 68.53239078131664],
    26: [54.62522291055177, 0.642824484736995, 0.3447014240521014, -7.312010448624944, 68.06306434816477],
    27: [56.33070640860477, 0.6319534064470923, 0.32757464364140026, -7.591354864076678, 67.60250355069927],
    28: [57.96919047285102, 0.6215002787949401, 0.3103000648411148, -7.862985281730286, 67.10621230801813],
    29: [59.61215111817762, 0.611254689441749, 0.29277649839858416, -8.10699025081541, 66.52592861107898],
    30: [61.17981540026268, 0.6014032411705779, 0.27575789722974464, -8.349863378087106, 65.94739811961722],
    31: [62.6762833023198, 0.5918575743502972, 0.2594759634441357, -8.57903211178329, 65.3691338070918],
    32: [64.70801280178807, 0.5823049587564848, 0.24256259613252112, -8.767443350540217, 66.33783139653727],
}

SURGE_BETA_H_ORDINARY = {
    1: [-0.002886576916708845, 0.011671754009573399, 0.0],
    2: [-0.00592378703625743, 0.023899972631717756, 0.0],
    3: [-0.009041704584648681, 0.036415938196278454, 0.0],
    4: [-0.01219543803205595, 0.049110071397481185, 0.0],
    5: [-0.015350888185437075, 0.06181035365209507, 0.0],
    6: [-0.018420661076324195, 0.07423691052614782, 0.0],
    7: [-0.021394920909669924, 0.08633632353343737, 0.0],
    8: [-0.02424467771307305, 0.0980310273267727, 0.0],
    9: [-0.026980288486126696, 0.10928895196959472, 0.0],
    10: [-0.029549319328648453, 0.11989779985123712, 0.0],
    11: [-0.03192588355430174, 0.12977750733246557, 0.0],
    12: [-0.034138825613642544, 0.13905735203593372, 0.0],
    13: [-0.03854987521776765, 0.13684713620416616, 0.31975308061151375],
    14: [-0.040147846444183385, 0.1460172231906034, 0.14196357267570592],
    15: [-0.041508158146987946, 0.15421870859625642, 0.0830643550254206],
    16: [-0.04268498026217782, 0.16182053338789715, 0.05301786024660435],
    17: [-0.043668206409878944, 0.1688815811018003, 0.03425031408077551],
    18: [-0.044491598176077764, 0.17539233479257388, 0.021283466644893938],
    19: [-0.04513680150255814, 0.181175268962632, 0.0121459428052565],
    20: [-0.045660579085678304, 0.18655683631874223, 0.004981103301492306],
    21: [-0.04603949452104424, 0.1915305593937949, -0.0007726364329066677],
    22: [-0.04629069414309663, 0.19568496330153748, -0.004957770252582962],
    23: [-0.04639144469435254, 0.19898020994931126, -0.007921925059307286],
    24: [-0.04635318954974436, 0.2011266215239124, -0.009710159459942495],
    25: [-0.046249976367734556, 0.20308699010915449, -0.01138007366588142],
    26: [-0.046046230004333284, 0.20381044688335617, -0.0121432389587806],
    27: [-0.045821043536761634, 0.20454500837362707, -0.012940395736052426],
    28: [-0.04549011109567538, 0.2042875600603028, -0.013033900671371354],
    29: [-0.0452150163544407, 0.20473258284071277, -0.01438293171030452],
    30: [-0.044930799361015225, 0.20464178455927226, -0.015336738940850133],
    31: [-0.04460441379065275, 0.204247078634685, -0.016056666555009303],
    32: [-0.044302322309138616, 0.20356180239552502, -0.016434002657438176],
}

SURGE_BETA_M_ORDINARY = {
    1: [-0.00406545672097116, 0.01590525003312617, 0.0],
    2: [-0.00796078966934943, 0.03119361081120842, 0.0],
    3: [-0.011797949386683703, 0.04622598302779381, 0.0],
    4: [-0.015488722419804405, 0.06066793300627554, 0.0],
    5: [-0.01913602603041741, 0.07492989960599318, 0.0],
    6: [-0.022501037528512655, 0.0881434641036916, 0.0],
    7: [-0.025491015913958165, 0.09992380058751052, 0.0],
    8: [-0.02813307317184765, 0.1103867900084062, 0.0],
    9: [-0.030496312290195796, 0.11977733636508721, 0.0],
    10: [-0.0325982552204314, 0.1281765378482672, 0.0],
    11: [-0.03426163190183755, 0.13487417669243812, 0.0],
    12: [-0.03569540518176187, 0.14067061127901237, 0.0],
    13: [-0.030792192606954, 0.17339107071397222, -0.8190933903538838],
    14: [-0.03131713379917031, 0.1803243196071878, -0.44660163354854543],
    15: [-0.03152272044141918, 0.18504318397940617, -0.3170869848875016],
    16: [-0.03165708474704865, 0.18930118428880266, -0.2515432255236987],
    17: [-0.031579155272972996, 0.192565563576729, -0.21148364664046715],
    18: [-0.03146973154838088, 0.1961944751305465, -0.1858791910001299],
    19: [-0.031107714213464737, 0.19804370453934936, -0.1657701569636248],
    20: [-0.030709365820616088, 0.19996051558823585, -0.15120943643161736],
    21: [-0.030122619503707537, 0.20134549496507453, -0.140144681428463],
    22: [-0.029558993895253863, 0.20367654427133086, -0.1327084036365561],
    23: [-0.028809384170200385, 0.20485162787594446, -0.12599933025326313],
    24: [-0.028072177671069704, 0.20635416809947044, -0.12082919676411011],
    25: [-0.02720556695741049, 0.20736867181256885, -0.11641663143678413],
    26: [-0.026394759063042367, 0.2091035555755062, -0.11323556681870917],
    27: [-0.025444929899051606, 0.20958567320659008, -0.10969067081289918],
    28: [-0.024483936966239066, 0.2097616400452411, -0.10633212768933246],
    29: [-0.023424909602934307, 0.2092530660941606, -0.10947841213385297],
    30: [-0.022364160943378633, 0.2088552016353471, -0.11270921394626639],
    31: [-0.02120584629574771, 0.20744771732128442, -0.11530510731478281],
    32: [-0.02004142690305058, 0.2057335563911657, -0.11767318009518765],
}

HARNEY_BETA_ORDINARY = {
    1: [-0.0011323537594773634, 0.9993010031021436, 0.18787799653396198, 0.0002042188584150209, 0.01906380793712001, 0.0006808930789266007, 0.041848388369174344, -1.0406690806133507e-06, 0.22432406890321954, 0.0, 0.0, -1.1797266617381593e-15, 0.0],
    2: [-0.004014756348038565, 0.9983538929668848, 0.34730898485225087, 0.0005077598382368001, 0.020120382378817553, 0.0010773507485229976, 0.06591247960013258, 2.102937406028455e-06, 0.24001067396353545, 0.0, 0.0, 0.0, 1.4264147790480028e-14],
    3: [-0.00721928687400913, 0.9973255426169843, 0.5024265824170618, 0.0007813405448855681, 0.021523610921674027, 0.001159503619759073, 0.08198203594714736, 6.371599123660938e-06, 0.27554315648070493, 0.0, 0.0, 0.0, 0.0],
    4: [-0.010788874712908098, 0.9961811246293251, 0.6437228348756124, 0.0010646714762066504, 0.09137576051555271, 0.0012307847761012538, 0.05801226863116959, 1.027133865951775e-05, 0.30186702849782565, -0.0703466599039765, 0.03845197861146133, -8.892435354407658e-15, -7.473382472757476e-17],
    5: [-0.014325665498220404, 0.9948805930635333, 0.7708361096821125, 0.0013141908701412377, 0.08430819972641687, 0.0012721004681501692, 0.1086256021891363, 1.5130891139544341e-05, 0.30808038115717234, -0.03642081327323631, 0.046981088396034196, -0.03377975362919425, -0.05632669656026815],
    6: [-0.018731516011245217, 0.9934939804255972, 0.8882545933835962, 0.0015771730483069607, 0.014879187606820596, 0.0012390398808651817, 0.12174535075098022, 2.0504193000020614e-05, 0.32240464796858004, 0.04058940301146065, 0.03408356875236546, -0.03805914756028299, -0.05457135183421578],
    7: [-0.023380099367282213, 0.9921292934099036, 0.9974071278272697, 0.00181111638548611, 0.02159074227544541, 0.0011154522264754075, 0.13510828915820045, 2.564876445870078e-05, 0.34455644051710704, 0.033769315175442134, 0.027841161882294234, -0.04165017987411117, -0.06036633117932752],
    8: [-0.028202595654568837, 0.9907002613787301, 1.0978676550989714, 0.002001889749486526, 0.03657757924710098, 0.0010101829223856534, 0.1457397064269122, 3.107596952199731e-05, 0.36257992825407864, 0.017865149288788497, 0.025603509363063614, -0.04674961561397138, -0.06879273578190193],
    9: [-0.03295180601552891, 0.989233548960915, 1.1935557978810036, 0.0022183729354721604, 0.03413780867340451, 0.0009566907645747743, 0.15611943553702298, 3.496681924685555e-05, 0.37956126246808314, 0.02065927285900391, 0.021747386102717564, -0.04786761632961171, -0.07728683399721642],
    10: [-0.037862189344467174, 0.987713868111432, 1.2819362731622255, 0.0024548882724077814, 0.03269176231277244, 0.0009405580776935483, 0.16024469823797424, 3.788484002816523e-05, 0.3947192228266608, 0.022050942179740053, 0.025849855479673348, -0.04746334746324983, -0.08765671995479264],
    11: [-0.04326319889143551, 0.9861744814270437, 1.3632183095816648, 0.0026861374075666114, 0.03281152258357366, 0.0008990650094750758, 0.1667786909190207, 4.1030653233055625e-05, 0.4088926759711887, 0.022174834890480735, 0.027134166512895318, -0.04766435121293231, -0.09814265906365731],
    12: [-0.04899986492772209, 0.9846068549282616, 1.437917743473702, 0.002897206636409217, 0.036120108858816787, 0.0008555762645118585, 0.17230659952793764, 4.442461955786326e-05, 0.42166278927314993, 0.01858652957789886, 0.029053649250620293, -0.048162926415042634, -0.10817176603242108],
    13: [-0.05468505055793021, 0.9828573280175862, 1.503659430589161, 0.0031266496847520385, 0.0364048543062303, 0.0007918959025209056, 0.1761526620747612, 4.875213632627046e-05, 0.42013947770606414, 0.019616702683670745, 0.031340663377236774, -0.05042795677267301, -0.11521549993135344],
    14: [-0.06102545093436986, 0.9811712713055103, 1.5661607801612092, 0.0033808686008497276, 0.03746352102686838, 0.0007316062549222898, 0.179007106822919, 5.346131807194782e-05, 0.43367942346832744, 0.01946192946915205, 0.03443264034523674, -0.0526075885760593, -0.12147719142359407],
    15: [-0.0679207330425252, 0.9794583839427018, 1.6217667432832743, 0.0036562661173220505, 0.03939883941060462, 0.0005832219493684649, 0.18494105093884317, 5.950758811216781e-05, 0.4464129363695291, 0.018168025350144716, 0.03392322494924192, -0.05512332757425959, -0.12791814972678264],
    16: [-0.07544903060756414, 0.9777106889939087, 1.6727018876185231, 0.003925356305589431, 0.041918828125457844, 0.00035144743212844746, 0.19088157551110324, 6.790669014511861e-05, 0.4566341496796933, 0.016011285134563513, 0.032841749122895655, -0.057967794043358216, -0.13302321345392376],
    17: [-0.0831829784538054, 0.9759237613655284, 1.7194076854777434, 0.0042163531602219025, 0.04496409540128104, 0.0001429586667130468, 0.19186424855428935, 7.715468822321237e-05, 0.4656222906330687, 0.012474685436998815, 0.037204991974730706, -0.059248500975426104, -0.1376353298386255],
    18: [-0.09127159100610056, 0.9741079069257478, 1.7611299082131568, 0.004505946036532982, 0.04754803190231066, -8.551898845592202e-05, 0.1931721193211519, 8.716345642265343e-05, 0.47346342936447794, 0.009610818877332398, 0.04107072408291438, -0.06080668789628851, -0.14210606543228668],
    19: [-0.09981400936113335, 0.9723049088603184, 1.8009783566333704, 0.004820731136984899, 0.049467708735347775, -0.0004197035080039244, 0.196557665376308, 9.805357684611884e-05, 0.48146486714738773, 0.007626765641663164, 0.042426750616349505, -0.06234157068408586, -0.1470841315143178],
    20: [-0.1087605844259483, 0.9704384134247679, 1.8381491195982629, 0.005129169331626963, 0.05255291439280246, -0.0009573115797956307, 0.20070618486119374, 0.0001127398197754202, 0.48853306736088375, 0.0037378206840585453, 0.042601393433363485, -0.06357281104285462, -0.15356784609357038],
    21: [-0.11772284657266634, 0.9686109366612016, 1.8776529219570242, 0.005418879915036476, 0.05443240132512823, -0.0015382882227171673, 0.2033231833727588, 0.00012753939889820432, 0.4934258702129775, 0.0016253240483105752, 0.043787518770376864, -0.0652232785903853, -0.15829942931724647],
    22: [-0.1271236291921077, 0.9667996241557955, 1.9239969519045093, 0.005657436858897793, 0.05501372013422867, -0.0023021421764351847, 0.20747310052111506, 0.00014509779477591127, 0.49893440095714175, 0.0015226005021909024, 0.042292160813530544, -0.06653304548919597, -0.1627022641055776],
    23: [-0.13702520216898725, 0.9650102854124154, 1.9711464160363168, 0.005876522941118699, 0.055084226037369316, -0.0031695241893250057, 0.21302792614212368, 0.00016420388499104394, 0.5038037715870485, 0.0021255924867369033, 0.03866035146783872, -0.06749929693587722, -0.16684273076853048],
    24: [-0.14614936803803072, 0.9632833657915929, 2.019219612657895, 0.006085622602216455, 0.055772668057869325, -0.003993368926499192, 0.21786663203138582, 0.0001780499876880691, 0.5116877204348014, 0.0018775426221553683, 0.03595259866880486, -0.06844696737235181, -0.16955269225255637],
    25: [-0.1559099503252088, 0.9614152790686908, 2.0605152940526956, 0.006318679737713731, 0.05661011848302951, -0.004876232422776327, 0.2193883394512435, 0.0001968860872687017, 0.5166114624526249, 0.0010798719923892884, 0.03700245577522738, -0.06847849628635716, -0.17201019265988993],
    26: [-0.16535280575737277, 0.959520697118461, 2.087175936772169, 0.006556824570229296, 0.058072212301068765, -0.00550657515074375, 0.22090509562887134, 0.00021204115234156, 0.5239646928114089, -0.0005323689739486284, 0.03811157911140055, -0.06909842019224151, -0.17404493490722955],
    27: [-0.17523754166658637, 0.9575875434498947, 2.1068626932888344, 0.0068024679491627965, 0.06087863517097388, -0.006152232755459779, 0.22221895485600515, 0.0002289956958563011, 0.5290621724243243, -0.00433608051602586, 0.03935015617140463, -0.06923096229865547, -0.1763000282288383],
    28: [-0.18543399510053984, 0.9555735797918601, 2.1210993631015103, 0.006999102751523794, 0.06359629903494075, -0.00672594798950408, 0.22293361228804998, 0.00024856151159879686, 0.5346453190436465, -0.00785055068994395, 0.04081494609565467, -0.06964374736657326, -0.17912070359860435],
    29: [-0.19562758945474396, 0.9534934139004787, 2.132307076802034, 0.0071175264876771815, 0.06595850538851747, -0.007157991022837666, 0.22174800728846727, 0.0002706963198870819, 0.5367710842853791, -0.010664705795459403, 0.04373297894354155, -0.07127217645281753, -0.180669279836283],
    30: [-0.2050261077240807, 0.9514659263987572, 2.145577192577988, 0.007193587755335977, 0.06875881753171928, -0.007549899061534205, 0.22043491845417842, 0.0002891701126464999, 0.5384227731895326, -0.014195575864947681, 0.0467286298541302, -0.0727930378749681, -0.18193766730740474],
    31: [-0.21444960212821051, 0.9494800330132401, 2.15771648509453, 0.007294443919462262, 0.07167926212552418, -0.007994461273566105, 0.21993822044254435, 0.00030684444911787827, 0.5396342539062294, -0.018136139263276913, 0.04891161083008135, -0.07379938697816549, -0.18409261665006277],
    32: [-0.22292364181177937, 0.9473951424214172, 2.1669541847114706, 0.007437673437941046, 0.07751585866369694, -0.008480571317784772, 0.22209885872814444, 0.0003259918306005355, 0.5377476793950124, -0.0246027771706177, 0.051440295660704405, -0.0671386145929261, -0.15810130031449857],
}

MONROE_BETA_ORDINARY = {
    1: [-0.002428190832145955, 0.9979818369339317, 0.12907820233863307, 0.0002691380173359415, 0.011059987199711591, 0.000577792808090191, 0.04716386560921671, 1.013905495990351e-05, 0.47996689456815017, 0.0, 0.0, -1.0657405948147906e-16, 0.0],
    2: [-0.005975174194809869, 0.995824202367461, 0.2291332411339389, 0.0006119647579119736, 0.00977286180802037, 0.0007652719943299501, 0.06600193719826739, 2.3400769759157612e-05, 0.48335324395429646, 0.0, 0.0, 0.0, -1.4210854715202004e-14],
    3: [-0.009483338844571861, 0.9937145368503763, 0.32494383134675353, 0.0009726899069514267, 0.009532878085039762, 0.0009084615476368987, 0.07444432986282695, 3.544886788518866e-05, 0.4949812155831751, 0.0, 0.0, 5.158489204068415e-16, 0.0],
    4: [-0.013081931952439436, 0.9913205645225377, 0.4067459316439007, 0.001344878164777935, 0.03422394697753181, 0.001166634224410743, 0.05452777534769264, 4.835515069025685e-05, 0.5105477083061188, -0.02433359172292452, 0.026759172170143525, 6.084331328143782e-15, 0.0],
    5: [-0.01766684089764374, 0.9883309620206525, 0.4572436003767155, 0.00174329489428134, 0.031148780025599225, 0.0015041726218206779, 0.08404466940147588, 6.722351983444459e-05, 0.5375889196981732, -0.004991990484824928, 0.031232877449941868, -0.018307451735868556, -0.034986162547361116],
    6: [-0.022528184610848347, 0.9853708144527299, 0.5047537345272116, 0.002102372277285013, 0.005528358566651249, 0.0017155542299774884, 0.08511815137099538, 8.666452039322551e-05, 0.5567741826250499, 0.021441853009190204, 0.029164388738649037, -0.016247673868610334, -0.03533395041628732],
    7: [-0.027571364086041036, 0.9825913062506731, 0.5534814326206924, 0.0023906353204948354, 0.008208110252771397, 0.001825336088869969, 0.08697033513055587, 0.00010614461465213676, 0.5697279429122514, 0.018664638170402953, 0.029759295322033533, -0.01546028252832053, -0.04004136611925292],
    8: [-0.03302804642040497, 0.9798568717607286, 0.598523479385332, 0.0026177272935675416, 0.01250242101711601, 0.0019232821508166325, 0.09288605679304189, 0.00012709383089651205, 0.577055332852537, 0.016016368539405034, 0.02418534074839353, -0.017494668363714244, -0.043379446489611416],
    9: [-0.038986638630923096, 0.976959608625203, 0.6345842504915631, 0.002865419845391949, 0.012415175666425374, 0.002119057670962925, 0.0934770959052631, 0.00014988206777583732, 0.584108232761829, 0.018072201606842087, 0.023928840259098486, -0.01879034307749422, -0.045684304658474166],
    10: [-0.04532619157239588, 0.974057637854535, 0.6674696018670203, 0.0030817637433646398, 0.01420411412926528, 0.002295473087202295, 0.09146471561971153, 0.0001739884213170733, 0.590336018049571, 0.0179398813925428, 0.02679184780784281, -0.020606655241989364, -0.047649482408482595],
    11: [-0.05204153620489571, 0.9712761704776673, 0.7001986745251534, 0.0032660830600968476, 0.016356514901877502, 0.0024307497082949464, 0.09069381121868453, 0.00019883176530940378, 0.5921623304808501, 0.017327412941226777, 0.02842617264887144, -0.022809680736330024, -0.050069669326452515],
    12: [-0.05900250291004869, 0.9685401456702349, 0.7313445758762696, 0.00342888001364152, 0.019105840245489246, 0.0025812866975743077, 0.08900416996319666, 0.00022424689891269953, 0.5929934341038533, 0.015742358421341994, 0.030812682804217225, -0.025007401168929605, -0.052045812734431596],
    13: [-0.06898108254237183, 0.9670849885277326, 0.7680303650486846, 0.0035743642730289224, 0.018779109431070314, 0.0028874434533151545, 0.08775382466270788, 0.00025155799790101195, 0.616199034770605, 0.017394808746278995, 0.03177238237572451, -0.02724928472002514, -0.05228488525516355],
    14: [-0.07704820502029391, 0.9643749845786982, 0.7898933069870175, 0.0037423125337655515, 0.019630667470381523, 0.0030803689693652816, 0.08574824969816676, 0.00028030378816581964, 0.6207573630541808, 0.017938871800701944, 0.034810834803157435, -0.030229701067593075, -0.053728137890017055],
    15: [-0.08554751341108408, 0.9617943898136422, 0.8113461512251697, 0.003903842582473836, 0.020173471979838174, 0.0032425814731160646, 0.08586146582883517, 0.0003098669184189394, 0.6215744681197913, 0.01882385921744356, 0.035159610776149486, -0.03341797076966294, -0.05480477257079132],
    16: [-0.09397897837586767, 0.9592776812894196, 0.8337562661230343, 0.004053329347968873, 0.020783173174416095, 0.0033873715159696764, 0.08601215180474828, 0.00033909095397132675, 0.6220835973002591, 0.019483977099546877, 0.035317556499833064, -0.03681303043183821, -0.05608804080623343],
    17: [-0.10273979870669404, 0.9567830727545261, 0.8542274734642279, 0.004214843560801357, 0.02113122704337363, 0.003551532392005333, 0.08494267647518156, 0.00036910223537333546, 0.6207474720100994, 0.020017900115843, 0.03728950702411772, -0.038881344419892966, -0.05838763464954393],
    18: [-0.11170065553710459, 0.9542608876890293, 0.8725349819114079, 0.004380325668736666, 0.02119752088132303, 0.0037242295321711907, 0.08466422148110339, 0.0003999179939340289, 0.6210362056000543, 0.02071907791363539, 0.0382541572731746, -0.04038270325488795, -0.06089848580460782],
    19: [-0.12095034814881343, 0.9518159949500543, 0.8905381619153269, 0.004576099978834805, 0.021908245942707866, 0.0038677981822748527, 0.08463601796715993, 0.00043115734679016813, 0.618440160755585, 0.020247170818342285, 0.03900539680523764, -0.041061671708869055, -0.06410563011171401],
    20: [-0.13019233128809993, 0.9493136735545473, 0.9075793470971901, 0.004793856852782037, 0.022850422977886878, 0.003994203350798306, 0.08421455819955066, 0.00046324814053143516, 0.6167690638729015, 0.0192752847888321, 0.04009272100667759, -0.04092884116982039, -0.06822584074303445],
    21: [-0.13969788435689018, 0.9468820840301201, 0.9245333756769143, 0.005010726732442613, 0.023283258868542305, 0.004118436804213799, 0.08389940668182898, 0.0004958829799656719, 0.613601080520834, 0.019087155263245684, 0.04065182251568625, -0.04085393564713252, -0.07115747751380475],
    22: [-0.14940642031072884, 0.9444286370276592, 0.9394186095417177, 0.005215116676143579, 0.02339957886787058, 0.004253536781580719, 0.08380371690680995, 0.0005294224053727701, 0.6138970529588124, 0.019378655150285293, 0.04072476166355235, -0.040729415315557196, -0.07346251940071316],
    23: [-0.15924265871845655, 0.9420249546135282, 0.9549447779915688, 0.005423750137161035, 0.023514087998496788, 0.004353095691374424, 0.0841576825162014, 0.0005634820886771651, 0.6125806003825502, 0.01973155906148636, 0.040055151567576656, -0.040859490420336014, -0.07553915785143966],
    24: [-0.16911959092464698, 0.9396055485841867, 0.968669735938308, 0.005652760615882692, 0.024052126186067765, 0.0044724500088624665, 0.08357853270583182, 0.0005975928866286019, 0.6133585765446299, 0.01942868306092517, 0.040425738752654025, -0.04094406060490008, -0.07677112711103294],
    25: [-0.1790255298952506, 0.9371906193524154, 0.9830016536214449, 0.005903751719152303, 0.02535474575273998, 0.004559019119358805, 0.08183176436887926, 0.0006317116642135606, 0.6122208042123685, 0.017710806222056084, 0.042753570111344064, -0.03998950578658494, -0.0790255223393648],
    26: [-0.18898927360989837, 0.9347334805283971, 0.995835293480004, 0.006171223171366042, 0.02667100418419898, 0.004631243243776811, 0.08057162324638605, 0.0006667165585718147, 0.6136525342672119, 0.015897332588690923, 0.04435709085753315, -0.03887627643743859, -0.0817237311580827],
    27: [-0.198973240992341, 0.9323709809124452, 1.0103276202808, 0.0064539744750467705, 0.028578849345893925, 0.00466882286073005, 0.07937016288175126, 0.0007014151433734653, 0.6122806503354679, 0.013065779925945018, 0.04593872393717988, -0.0378016427960074, -0.08467129874347719],
    28: [-0.20902377706526037, 0.929979759076683, 1.023731437486284, 0.006737294698721443, 0.029814049458957857, 0.004710214462353699, 0.0782706623460671, 0.0007365563655214028, 0.6117405107751474, 0.011406846336023945, 0.04735473648699731, -0.037084538159424835, -0.08777952048683987],
    29: [-0.21906164237852893, 0.9275691350513386, 1.0381415760109953, 0.007021067496453666, 0.03073284488680149, 0.00477599094614757, 0.07631506651362144, 0.0007719500411761196, 0.6094746296335264, 0.010489660405365173, 0.049953557331316185, -0.037757928988646355, -0.09058087068697399],
    30: [-0.22907782658526996, 0.9251628510482326, 1.0527837936813698, 0.0072938201943750225, 0.03152001359137958, 0.004868488565165636, 0.07424918835843544, 0.0008072327091610035, 0.608589915381285, 0.009824883407429947, 0.05264939627846915, -0.038850574133735355, -0.09281178909866551],
    31: [-0.23909722165040254, 0.9228315957874216, 1.0681645554142518, 0.007552708404986075, 0.03244993839620655, 0.004952145368914879, 0.07213118480205682, 0.0008419404973251378, 0.6067304513540318, 0.008864426555445613, 0.05547178172399057, -0.03980275263762271, -0.09447102093374149],
    32: [-0.24845373375687574, 0.9204657410836397, 1.0823562722047657, 0.007829145050545026, 0.03471528143699504, 0.004984907474198297, 0.07087743152109338, 0.0008762923848103838, 0.6030490860811223, 0.006792558495120581, 0.05715291613225364, -0.035063668852613514, -0.07676251395431868],
}

# Day-1-binary / day-2+-continuous-severity-blend regime hybrid, decayed bias anchor, and the
# out-of-training-envelope flag - must match predict_jesup_personal2.py's personal2_forecast()
# exactly; see that file's own comments for the full validation story behind each constant below.
DAY1_STEPS = 4
BLEND_LOW, BLEND_HIGH = 0.1, 0.5
BIAS_HALF_LIFE_DAYS = 8.0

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

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def personal2_forecast(max_horizon_steps=MAX_HORIZON_STEPS, bias=None):
    """Verbatim adaptation of predict_jesup_personal2.py's personal2_forecast() - same logic,
    just referencing this file's own top-level names instead of a p1./fetch_asos_6h. module
    prefix. All its print() calls get swallowed by main()'s redirect_stdout, same as Personal
    1.0's - the progress heartbeat (not stdout) is what keeps a-Shell alive during this, the
    slowest part of the whole run (~80s)."""
    print("Fetching live 6-hourly Harney/Monroe/Wekiva/surge/rain conditions (Personal 2.0)...")
    jobs = {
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
    wekiva_rain_hist = sfb  # documented simplification - see predict_jesup_personal2.py

    today = max(dt for dt in harney if dt in monroe)
    print(f'  reference 6-hour bin: {today}')

    if bias is None:
        last_jesup, _ = latest_jesup_level()
        # Same cross-lake outlier check as main()'s own bias anchor (see cross_check_lakes()) -
        # this is a SEPARATE, independent live read of Harney/Monroe/Jesup (not the one main()
        # already checked), so it needs its own guard against a single bad reading silently
        # biasing this entire forecast trajectory.
        h_navd88, m_navd88, last_jesup = cross_check_lakes(
            harney[today] - HARNEY_NAVD88_OFFSET, monroe[today] - MONROE_NAVD88_OFFSET, last_jesup)
        bias = last_jesup - predict(h_navd88, m_navd88)
    print(f'  Live bias correction applied: {bias:+.3f} ft')

    storm = is_storm_regime(harney, monroe, basin_hist, local_hist, surge, today)
    print(f'  Regime detected: {"STORM" if storm else "ordinary"} (day 1 only - days 2+ use a continuous severity blend)')

    envelope_breaches = []
    severity_flags = []
    # Expected-error calibration - see predict_jesup_personal2.py's own comment on this exact
    # block for the full validation story (a signed-residual regression and a trailing-rain
    # threshold were tried and failed; this severity-based one strengthens out-of-sample instead
    # of degrading: +0.40 train / +0.34 2022 holdout / +0.69 on the 2026 event). `severity` is not
    # a new computation - it's the same ordinary/storm divergence already used for the blend below.
    ERROR_FLAG_A, ERROR_FLAG_B, ERROR_FLAG_C = 0.091, 1.856, 0.0478  # inches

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
        h_k -= HARNEY_NAVD88_OFFSET
        m_k -= MONROE_NAVD88_OFFSET
        j_k = predict(h_k, m_k) + decayed_bias(bias, k)
        traj.append((k, h_k, m_k, j_k, severity))

        k_qpf = min(k, QPF_HORIZON_STEPS)
        frb = future_sum(basin_forecast, today, k_qpf)
        frl = future_sum(local_forecast, today, k_qpf)
        if (frb is not None and frb > TRAIN_FRB_MAX[k]) or (frl is not None and frl > TRAIN_FRL_MAX[k]):
            envelope_breaches.append((k, frb, frl))

        if severity > BLEND_HIGH:
            expected_error_in = ERROR_FLAG_A + ERROR_FLAG_B * severity + ERROR_FLAG_C * k
            severity_flags.append((k, severity, expected_error_in))

    if envelope_breaches:
        print('WARNING: forecast rain exceeds anything seen in training at some lead time(s) - '
              'this model is EXTRAPOLATING there, not interpolating. Treat those points as lower-confidence.')

    if severity_flags:
        worst = max(severity_flags, key=lambda f: f[2])
        print(f'CONFIDENCE NOTE: regime disagreement elevated at {len(severity_flags)} lead time(s) - '
              f'worst at day {worst[0]/4:.2f} (severity={worst[1]:.2f}, expected error ~{worst[2]:.1f}in, '
              f'vs ~1.8in typical). See AGENTS.md for validation.')

    if traj:
        peak = max(traj, key=lambda row: row[3])
        print(f'Personal 2.0 predicted crest: {peak[3]:.2f} ft, {peak[0]/4:.2f} days out')
    return traj, today

# ===========================================================================
# Alert logic
# ===========================================================================
def norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))

def prob_exceeds(median, sigma, threshold):
    if sigma is None or sigma <= 0:
        return 1.0 if median > threshold else 0.0
    return 1 - norm_cdf((threshold - median) / sigma)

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

def fmt_date(dt_utc):
    dt = to_eastern(dt_utc)
    return f'{dt.strftime("%a")} {dt.month}/{dt.day}'

def best_for(points, threshold):
    best_pct, best_dt = 0, None
    for dt, median, sigma in points:
        pct = round(prob_exceeds(median, sigma, threshold) * 100)
        if pct > best_pct:
            best_pct, best_dt = pct, dt
    return best_pct, best_dt

def _gauge_pipeline(lid, navd88_offset):
    """Everything needed for one gauge (Harney or Monroe): its NWS forecast, flood-category
    stages, and the HEFS uncertainty chart - run as ONE task so the slow HEFS PNG fetch can start
    the moment this gauge's own small prerequisites are ready."""
    forecast, issued = nws_forecast(lid, navd88_offset=navd88_offset)
    cats = hefs_fetch_flood_categories(lid)
    issued_dt = datetime.datetime.fromisoformat(issued.replace('Z', '+00:00'))
    hefs_pts, note = None, None
    try:
        hefs_pts = hefs_fetch_points(lid, cats, issued_dt)
    except HefsParseError as e:
        note = str(e)
    return forecast, issued, hefs_pts, note

def _format_forecast_line(emoji, label, nws_pct, nws_dt, p2_pct, p2_dt):
    """One forecast-style alert line ('73% (41%) chance of X on <date> (NWS model prediction)'),
    combining both models exactly as flood_alert.py does (higher as primary, lower in parentheses
    as secondary, or whichever ONE model is active if only one shows risk). Returns None - not a
    string - when neither model gives this tier any meaningful odds, so a caller that needs to
    report on an inactive tier (the "what's next" line below) can tell the difference between
    "no risk" and an empty string."""
    nws_active = nws_pct >= MIN_REPORT_PCT
    p2_active = p2_pct >= MIN_REPORT_PCT
    if nws_active and p2_active:
        if nws_pct >= p2_pct:
            primary_pct, primary_dt, primary_model, secondary_pct = nws_pct, nws_dt, 'NWS', p2_pct
        else:
            primary_pct, primary_dt, primary_model, secondary_pct = p2_pct, p2_dt, 'personal', nws_pct
        return f'{emoji}{primary_pct}% ({secondary_pct}%) chance of {label} {fmt_date(primary_dt)} ({primary_model} model prediction)'
    elif nws_active:
        return f'{emoji}{nws_pct}% chance of {label} {fmt_date(nws_dt)} (NWS model prediction)'
    elif p2_active:
        return f'{emoji}{p2_pct}% chance of {label} {fmt_date(p2_dt)} (personal model prediction)'
    return None

def _report_flood_status(tier_results, highest_passed_idx, last_jesup, hefs_note):
    """Prints the final alert line(s). These are INDEPENDENT facts, not a single chosen tier - a
    user caught an earlier version losing the "already past" line entirely whenever a HIGHER tier
    also had forecast odds, and separately asked to see odds/dates for EVERY tier with real odds,
    not just the single most severe one (previously, a higher tier with any odds silently
    suppressed every lower active tier even when it had its own real percentage/date - e.g.
    showing only "garage entry" while water meter submersion, also forecast with real odds, went
    unmentioned). Each of the following prints whenever it applies:

    1. ALREADY PASSED (whenever the real, live Jesup reading - not a forecast - already exceeds
       the highest threshold it has reached): report the margin in feet+inches, not a percentage
       (and not decimal feet - every other height this project shows a person is FT/IN, a user
       pointed out this one should be too). A forecast percentage answers "how likely is this to
       happen" - once it has already happened, that framing is actively confusing ("100% chance of
       shed contact on a day in the past" reads like a prediction, not a fact). "Already past shed
       contact by 6 IN" says the true thing plainly. `highest_passed_idx` is computed in main() from
       `last_jesup` directly against THRESHOLDS, entirely independent of what either model predicts.
    2. STILL AHEAD (one line per tier): every tier strictly above whatever's already passed - or,
       if nothing has been passed yet, anywhere in THRESHOLDS - that shows real odds from either
       model before the forecast window ends gets its own percentage + date line via
       _format_forecast_line(), in increasing-severity order - per an explicit correction: "I also
       want to know the odds and dates of the things in between [...]", not just the single
       highest tier with any odds. If nothing at all above the passed point shows any odds, says so
       explicitly ("No predicted risk of X") rather than staying silent, naming whichever tier is
       nearest since all of them are equally at zero in that case."""
    if highest_passed_idx is not None:
        threshold, emoji, label = THRESHOLDS[highest_passed_idx]
        margin_in = round((last_jesup - threshold) * 12)
        print(f'{emoji} Already past {label} by {_format_delta_inches(margin_in)} '
              f'(current level {ft_in(last_jesup)}, threshold {ft_in(threshold)})')

    start = highest_passed_idx + 1 if highest_passed_idx is not None else 0
    any_active = False
    for i in range(start, len(tier_results)):
        active, threshold, emoji, label, nws_pct, nws_dt, p2_pct, p2_dt = tier_results[i]
        if not active:
            continue
        any_active = True
        print(_format_forecast_line(emoji, label, nws_pct, nws_dt, p2_pct, p2_dt))

    if not any_active and highest_passed_idx is not None and start < len(tier_results):
        nearest_label = THRESHOLDS[start][2]
        print(f'No predicted risk of {nearest_label}.')

    if hefs_note:
        print(f'(note: {hefs_note})')

def reporting_sanity_check():
    """Run once at import time (never silently skipped - an AssertionError here means the alert
    logic itself is broken, which should stop the script rather than print a wrong line) to prove
    _report_flood_status() gives EVERY active tier above the passed point its own line, in
    increasing-severity order, skipping inactive ones in between without dropping the active tiers
    past them, and still falls back to "No predicted risk of X" when nothing above the passed point
    has any odds at all."""
    def run(tier_results, highest_passed_idx, last_jesup):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            _report_flood_status(tier_results, highest_passed_idx, last_jesup, None)
        return buf.getvalue()

    some_dt = datetime.datetime(2026, 6, 1)

    # Case A: two active tiers, nothing passed yet -> BOTH get their own line, in order.
    tiers = [(True, 8.0, '', 'shed contact', 80, some_dt, 0, None),
             (True, 9.0, '', 'water meter submersion', 5, some_dt, 0, None)]
    out = run(tiers, None, 7.0)
    assert 'shed contact' in out and 'water meter submersion' in out
    assert out.index('shed contact') < out.index('water meter submersion')

    # Case B: inactive tiers sitting between two active ones must not swallow the farther active
    # tier - per an explicit correction, odds/dates for things "in between" (e.g. water meter,
    # well pump) must be reported, not suppressed just because a higher tier also has odds.
    tiers = [(True, 8.0, '', 'shed', 100, some_dt, 0, None),
             (True, 9.0, '', 'water meter', 40, some_dt, 0, None),
             (False, 9.4, '', 'well pump', 0, None, 0, None),
             (True, 9.7, '', 'garage', 7, some_dt, 0, None),
             (False, 10.7, '', 'house', 0, None, 0, None)]
    out = run(tiers, 0, 8.3)  # shed already passed
    assert 'Already past shed' in out
    assert 'water meter' in out and 'garage' in out and 'well pump' not in out and 'house' not in out

    # Case C: nothing above the passed point has any odds -> explicit "No predicted risk" line
    # naming the nearest tier, not silence.
    tiers = [(True, 8.0, '', 'shed', 100, some_dt, 0, None),
             (False, 9.0, '', 'water meter', 0, None, 0, None)]
    out = run(tiers, 0, 8.3)
    assert 'No predicted risk of water meter' in out

reporting_sanity_check()

def main():
    _report(1, 'starting')  # first call, main thread, before anything else
    with contextlib.redirect_stdout(io.StringIO()):
        now = datetime.datetime.now(datetime.timezone.utc)

        # Phase 1: independent live reads, concurrent (I/O-bound). Personal 2.0's own fetch
        # is included here too (bias=None, so it self-computes its own quick Harney/Monroe/
        # Jesup bias read rather than threading a cross-phase dependency through - a small,
        # cheap redundant fetch, no longer worth avoiding now that "execute long" mode removes
        # the time pressure that originally motivated squeezing out every redundant call).
        # Every wait below goes through _wait_for(), not a plain .result(), so progress keeps
        # getting reported FROM THE MAIN THREAD while each one is pending - see this file's
        # progress-reporting section for why a separate heartbeat thread doesn't work here.
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            f_harney = ex.submit(_retry, lambda: latest_instantaneous('02234000', navd88_offset=HARNEY_NAVD88_OFFSET))
            f_monroe = ex.submit(_retry, lambda: latest_instantaneous('02234500', navd88_offset=MONROE_NAVD88_OFFSET))
            f_jesup = ex.submit(_retry, latest_jesup_level)
            f_harney_pipe = ex.submit(_retry, lambda: _gauge_pipeline('GENF1', HARNEY_NAVD88_OFFSET))
            f_monroe_pipe = ex.submit(_retry, lambda: _gauge_pipeline('SNFF1', MONROE_NAVD88_OFFSET))
            f_p2 = ex.submit(personal2_forecast)
            last_harney = _wait_for(f_harney, 50, 'fetching Harney gauge')
            last_monroe = _wait_for(f_monroe, 80, 'fetching Monroe gauge')
            last_jesup, _ = _wait_for(f_jesup, 110, 'fetching Jesup level')
            # Cross-lake outlier check (see cross_check_lakes()'s docstring above) - must run
            # before ANY of these three readings are used, since `bias` below is a live
            # bias-correction anchor that would otherwise silently inherit a single bad reading
            # and apply its error to every forecast point downstream.
            last_harney, last_monroe, last_jesup = cross_check_lakes(last_harney, last_monroe, last_jesup)
            harney_fc, harney_issued, harney_hefs, harney_note = _wait_for(f_harney_pipe, 150, 'fetching NWS forecast + HEFS chart - Harney')
            monroe_fc, monroe_issued, monroe_hefs, monroe_note = _wait_for(f_monroe_pipe, 220, 'fetching NWS forecast + HEFS chart - Monroe')
            try:
                # the slow leg, ~80s - no finer-grained sub-progress available from inside it,
                # so _wait_for just keeps reporting this same label/value every POLL_SECONDS
                # until it's done.
                p2_traj, p2_today = _wait_for(f_p2, 300, 'running Personal 2.0 model (~80s)', indeterminate=True)
                p2_error = None
            except Exception as e:
                p2_traj, p2_today, p2_error = [], None, str(e)
            _report(900, 'Personal 2.0 model complete')

        if harney_hefs is not None:
            # NAVD88 (not native) - same as the chart; see hefs_parse.py's module docstring for
            # how that was confirmed - a previous wrong "native" assumption here made this check
            # fail on essentially every real chart, needlessly discarding good HEFS data.
            live_harney_navd88 = last_harney
            try:
                check_matches_reality(harney_hefs, now, live_harney_navd88)
            except HefsParseError as e:
                harney_note = _range_mismatch_note(harney_hefs, now, live_harney_navd88, 'Harney', str(e))
                harney_hefs = None
        if monroe_hefs is not None:
            live_monroe_navd88 = last_monroe
            try:
                check_matches_reality(monroe_hefs, now, live_monroe_navd88)
            except HefsParseError as e:
                monroe_note = _range_mismatch_note(monroe_hefs, now, live_monroe_navd88, 'Monroe', str(e))
                monroe_hefs = None

        bias = last_jesup - predict(last_harney, last_monroe)
        hefs_note = harney_note or monroe_note

        nws_points = []
        for t in sorted(set(harney_fc) & set(monroe_fc)):
            h, m = harney_fc[t], monroe_fc[t]
            central = predict(h, m) + bias
            tdt = datetime.datetime.fromisoformat(t.replace('Z', '+00:00'))
            days_ahead = (tdt - now).total_seconds() / 86400.0
            if days_ahead <= 0:
                continue
            sigma = None
            if harney_hefs is not None and monroe_hefs is not None:
                try:
                    # hefs_interp's values are already NAVD88 (confirmed - see hefs_parse.py's
                    # module docstring), no offset conversion needed before predict().
                    h_lo, h_med, h_hi = hefs_interp(harney_hefs, tdt)
                    m_lo, m_med, m_hi = hefs_interp(monroe_hefs, tdt)
                    j_med_hefs = predict(h_med, m_med) + bias
                    j_hi_hefs = predict(h_hi, m_hi) + bias
                    sigma_hefs_upper = max(0.01, (j_hi_hefs - j_med_hefs) / 1.645)
                    sigma = math.sqrt(sigma_hefs_upper ** 2 + translation_rmse(days_ahead) ** 2)
                except HefsParseError as e:
                    if hefs_note is None:
                        hefs_note = f'some forecast times fell outside the HEFS chart range ({e})'
            if sigma is None:
                sigma = sigma_for_step(days_ahead * 4)
            nws_points.append((tdt, central, sigma))

        p2_points = []
        if p2_traj and p2_today is not None:
            p2_today_dt = p2_today.replace(tzinfo=datetime.timezone.utc)
            for k, h_k, m_k, j_k, severity in p2_traj:
                target_dt = p2_today_dt + k * STEP
                p2_points.append((target_dt, j_k, sigma_for_step(k)))
        elif p2_error:
            hefs_note = hefs_note or f'Personal 2.0 unavailable this run - {p2_error}'

    # Compute per-threshold, per-model best (pct, date); find the most severe ACTIVE tier.
    tier_results = []
    for threshold, emoji, label in THRESHOLDS:
        nws_pct, nws_dt = best_for(nws_points, threshold)
        p2_pct, p2_dt = best_for(p2_points, threshold)
        active = nws_pct >= MIN_REPORT_PCT or p2_pct >= MIN_REPORT_PCT
        tier_results.append((active, threshold, emoji, label, nws_pct, nws_dt, p2_pct, p2_dt))

    # The highest threshold ALREADY passed by the real, live reading - independent of what any
    # model predicts, since that's a fact about the past/present, not a forecast.
    highest_passed_idx = None
    for i, (threshold, emoji, label) in enumerate(THRESHOLDS):
        if last_jesup > threshold:
            highest_passed_idx = i  # keep overwriting - last (highest) one passed wins

    _report(1000, 'done')
    if highest_passed_idx is None and not any(t[0] for t in tier_results):
        print('No elevated flood risk currently predicted.')
        if hefs_note:
            print(f'(note: {hefs_note})')
        return

    _report_flood_status(tier_results, highest_passed_idx, last_jesup, hefs_note)

if __name__ == '__main__':
    main()
