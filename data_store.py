"""Centralized data store for this project (everything except flood_alert_standalone_long.py,
which must stay single-file/standalone for iOS Shortcuts - never import this there).

Built per explicit user request after noticing the live pipeline independently re-fetched the same
Harney/Monroe USGS readings three separate ways and downloaded the same HEFS forecast chart PNG
2-3 times per cycle, and that ~80 one-off research scripts each re-parse the same local historical
files. This module is the one place that decides whether a network request is actually worth
making:
- An open-ended time series (Harney/Monroe/Jesup levels, daily rainfall, discharge, surge): fetch
  only the gap since the last cached point - never less than needed, never redundant.
- A fact tied to an immutable key (a HEFS chart for an ALREADY-KNOWN issuance time, a day's
  historical USGS reading): a cache hit is a correctness-guaranteed free lookup, not a heuristic -
  that issuance's data can never change once published.

Deliberately a LEAF module - imports nothing from this project except `live_series_cache` and
`hefs_parse` (both themselves leaves). `predict_jesup_crest.py`/`predict_jesup_personal2.py` import
THIS module (one direction only, no cycle) and their own fetch_*/latest_* functions now delegate
here; everything else in the repo that already called those functions keeps working unchanged and
transparently gets caching.
"""
import csv, datetime, json, math, os, re, struct, sys, urllib.error, urllib.parse, urllib.request
import live_series_cache as lsc
import hefs_parse

# Anchored one directory up from this file (not a bare relative path) so the cache always resolves
# to the same place - the private parent checkout's own cache/ - regardless of which directory a
# script importing this module happens to be invoked from (this module now lives inside the
# forecast/ submodule, run from a parent checkout that also has a sibling dashboard/ submodule).
CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'cache')
SERIES_DIR = os.path.join(CACHE_DIR, 'series')
ONCE_DIR = os.path.join(CACHE_DIR, 'once')
HEFS_DIR = os.path.join(CACHE_DIR, 'hefs')
FORECAST_DIR = os.path.join(CACHE_DIR, 'forecast')
GEO_DIR = os.path.join(CACHE_DIR, 'geo')
for _d in (SERIES_DIR, ONCE_DIR, HEFS_DIR, FORECAST_DIR, GEO_DIR):
    os.makedirs(_d, exist_ok=True)

# Datum offsets - canonical home (predict_jesup_crest.py re-exports these for every existing
# external caller - `from predict_jesup_crest import HARNEY_NAVD88_OFFSET` etc. - so moving the
# canonical values here doesn't break anything importing them from there).
HARNEY_NAVD88_OFFSET = 1.300
MONROE_NAVD88_OFFSET = 0.950
JESUP_LKJF1_NATIVE_OFFSET = 1.03

def _retry(fn, attempts=4, delay=1.0):
    """Same retry-with-backoff convention used throughout this project's live scripts. A 429
    (rate-limited) gets extra-respectful treatment: honor the server's Retry-After header if it
    sends one, otherwise back off harder than for an ordinary transient blip - the server is
    explicitly asking us to slow down, not just hiccuping. A non-retryable HTTP status (4xx other
    than 429) raises immediately rather than burning attempts."""
    last_exc = None
    for i in range(attempts):
        try:
            return fn()
        except urllib.error.HTTPError as e:
            last_exc = e
            if i == attempts - 1:
                raise
            import time
            if e.code == 429:
                wait = e.headers.get('Retry-After') if e.headers else None
                time.sleep(float(wait) if wait else 10.0 * (i + 1))
            elif e.code >= 500:
                time.sleep(delay * (i + 1))
            else:
                raise
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            last_exc = e
            if i < attempts - 1:
                import time
                time.sleep(delay * (i + 1))
    raise last_exc

def _fetch_via_curl(url, timeout, headers):
    """Fallback for hosts whose certificate chain Python's bundled OpenSSL rejects but Windows
    accepts (mdp.sjrwmd.com, from ~2026-12-21: 'self signed certificate in certificate chain').
    curl.exe uses Windows' own Schannel validation, so certificate checking stays ON."""
    import subprocess
    cmd = ['curl.exe', '-sS', '-f', '-L', '--max-time', str(int(timeout))]
    for k, v in (headers or {}).items():
        cmd += ['-H', f'{k}: {v}']
    r = subprocess.run(cmd + [url], capture_output=True, timeout=timeout + 15)
    if r.returncode != 0:
        raise urllib.error.URLError(f'curl fallback failed (exit {r.returncode}): '
                                    f'{r.stderr.decode(errors="replace").strip()[-300:]}')
    return r.stdout

def _fetch_url(url, timeout=30, headers=None):
    import ssl
    hdrs = headers or {'User-Agent': 'jesup-crest-model (research use)'}
    req = urllib.request.Request(url, headers=hdrs)
    def attempt():
        try:
            return urllib.request.urlopen(req, timeout=timeout).read()
        except urllib.error.URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError):
                return _fetch_via_curl(url, timeout, hdrs)
            raise
    return _retry(attempt)

# ---------------------------------------------------------------------------
# Generic primitives
# ---------------------------------------------------------------------------
# Lake-level caches keep this long so a flood's whole 'reality' line (onset -> crest -> recession) stays available to
# the vs.-reality charts. All three lakes share it (cross-validation pairs their timestamps).
LONG_RETENTION_DAYS = 150

def cached_series(name, fetch_fn, retention_days=35, overlap=datetime.timedelta(hours=2)):
    """(datetime, value) tuple-list cache, oldest first - thin name-based wrapper around
    live_series_cache.load_or_fetch (kept as the underlying merge/prune/persist mechanism)."""
    path = os.path.join(SERIES_DIR, f'{name}.json')
    return lsc.load_or_fetch(path, fetch_fn, retention_days=retention_days, overlap=overlap)

def _date_dict_path(name):
    return os.path.join(SERIES_DIR, f'{name}_daily.json')

def cached_date_dict(name, fetch_fn, start, overlap_days=3, max_age_days=1):
    """{date: value} cache, for the many `fetch_*` functions in predict_jesup_crest.py that return
    a dict keyed by date rather than a (dt, value) tuple list. `fetch_fn(start_date) -> {date:
    value}`. Loads the cache; if its newest key is already within `max_age_days` of today, returns
    it as-is (no fetch at all); otherwise fetches from `(newest_cached_key - overlap_days)` through
    today (or from `start` on a cold cache), merges, persists. `start`: a date or ISO date string -
    the earliest key ever wanted, used only when the cache is empty. Backward extension (asking for
    data earlier than anything cached) isn't handled - no caller in this project moves `start`
    backward across calls."""
    path = _date_dict_path(name)
    try:
        with open(path) as f:
            raw = json.load(f)
        cached = {datetime.date.fromisoformat(k): v for k, v in raw.items()}
    except (FileNotFoundError, json.JSONDecodeError):
        cached = {}

    today = datetime.date.today()
    if cached and max(cached) >= today - datetime.timedelta(days=max_age_days):
        return cached
    fetch_start = (max(cached) - datetime.timedelta(days=overlap_days)) if cached else (
        start if isinstance(start, datetime.date) else datetime.date.fromisoformat(start))

    fresh = fetch_fn(fetch_start)
    merged = dict(cached)
    merged.update(fresh)
    with open(path, 'w') as f:
        json.dump({k.isoformat(): v for k, v in merged.items()}, f)
    return merged

def cached_once(name, fetch_fn, max_age_days=1):
    """Whole-result {date: value} cache for a fetch with no incremental parameter at all (a
    multi-decade "whole history" pull, or a one-off script's single bespoke historical request) -
    only refetches if missing or older than max_age_days."""
    path = os.path.join(ONCE_DIR, f'{name}.json')
    try:
        mtime = datetime.datetime.fromtimestamp(os.path.getmtime(path))
        if datetime.datetime.now() - mtime < datetime.timedelta(days=max_age_days):
            with open(path) as f:
                raw = json.load(f)
            return {datetime.date.fromisoformat(k): v for k, v in raw.items()}
    except FileNotFoundError:
        pass
    result = fetch_fn()
    with open(path, 'w') as f:
        json.dump({k.isoformat(): v for k, v in result.items()}, f)
    return result

def cached_blob(name, fetch_fn, max_age_days=30):
    """Whole-result cache for a one-off script's bespoke fetch whose result isn't shaped like a
    {date: value} dict (a raw USGS/NOAA JSON response, a tuple, a list, a scalar) - stores
    whatever `fetch_fn()` returns as-is (must be JSON-serializable), no key transformation. Only
    refetches if the cached copy is missing or older than max_age_days. These back fixed
    historical windows (a specific storm's peak, a bygone date range) that will never change, so
    a long default is safe; a FAILED fetch is never cached (the exception simply propagates), so a
    transient network error doesn't get stuck for max_age_days."""
    path = os.path.join(ONCE_DIR, f'{name}.json')
    try:
        mtime = datetime.datetime.fromtimestamp(os.path.getmtime(path))
        if datetime.datetime.now() - mtime < datetime.timedelta(days=max_age_days):
            with open(path) as f:
                return json.load(f)
    except FileNotFoundError:
        pass
    result = fetch_fn()
    with open(path, 'w') as f:
        json.dump(result, f)
    return result

def cached_geo_file(name, fetch_fn, ext='tif', max_age_days=36500):
    """Whole-FILE cache for static geographic reference data (a DEM tile for a fixed bbox, a NHD
    waterbody polygon) - the same 'immutable key -> cache hit is a correctness-guaranteed free
    lookup' idea as cached_blob, but for binary content (GeoTIFF, etc.) that doesn't fit in a JSON
    file. Added after a real incident: a one-off research script pulled several DEM tiles and an
    NHD polygon straight from USGS into the session's own EPHEMERAL scratch directory, not through
    this module - exactly the 'might need to redownload a large/expensive fetch later' pattern
    this module exists to prevent (see the creek-discharge incident elsewhere in this file/AGENTS.md
    for the time-series version of the same mistake). Unlike a time series, a DEM tile for a fixed
    bbox+resolution never changes, so max_age_days defaults effectively-forever (100 years) rather
    than needing any 'gap since last fetch' logic at all - fetch_fn() -> raw bytes, called at most
    once per `name` ever. Returns the cached file's path (callers like rasterio want a path anyway,
    not bytes in memory)."""
    path = os.path.join(GEO_DIR, f'{name}.{ext}')
    try:
        mtime = datetime.datetime.fromtimestamp(os.path.getmtime(path))
        if datetime.datetime.now() - mtime < datetime.timedelta(days=max_age_days):
            return path
    except FileNotFoundError:
        pass
    data = fetch_fn()
    with open(path, 'wb') as f:
        f.write(data)
    return path

# ---------------------------------------------------------------------------
# Geographic reference data (DEM tiles, NHD waterbody polygons) - static, not time series.
# Lake Jesup/Harney/Monroe are a single contiguous hydraulic system (see check_lake_sill.py): the
# connecting river channel sits AT OR BELOW normal pool (~0.5 ft NAVD88), so there is no real
# separate "Jesup basin" to delineate - these DEM tiles cover the combined system, not Jesup alone.
# ---------------------------------------------------------------------------
_3DEP_BASE = 'https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage'

def _fetch_3dep_tile(bbox, pixel_m, image_sr=32617):
    import time
    width_m = (bbox[2] - bbox[0]) * 97648   # approx m/deg lon at ~28.7N
    height_m = (bbox[3] - bbox[1]) * 111320  # m/deg lat
    size_x, size_y = int(width_m / pixel_m), int(height_m / pixel_m)
    params = {
        'bbox': ','.join(str(x) for x in bbox), 'bboxSR': 4326, 'imageSR': image_sr,
        'size': f'{size_x},{size_y}', 'format': 'tiff', 'pixelType': 'F32',
        'noDataInterpretation': 'esriNoDataMatchAny', 'interpolation': 'RSP_BilinearInterpolation',
        'f': 'image',
    }
    url = _3DEP_BASE + '?' + urllib.parse.urlencode(params)
    # The 3DEP ImageServer intermittently 504s on first attempt even for modest requests
    # (observed live, not hypothetical) - a plain _retry-style backoff clears it.
    for attempt in range(6):
        try:
            return _fetch_url(url, timeout=150)
        except urllib.error.HTTPError:
            if attempt == 5:
                raise
            time.sleep(10)

# Jesup-tight bbox: fit around Lake Jesup's own NHD polygon (lon -81.290..-81.166, lat
# 28.697..28.787) plus a ~1 mi buffer, chosen to physically exclude Lake Monroe (only ~1.7 mi from
# Jesup's north edge) - found NOT to be enough once stage exceeds ~1.5 ft, since the system is one
# contiguous body of water from just above normal pool (see module comment above).
JESUP_TIGHT_BBOX = (-81.31, 28.69, -81.15, 28.805)
# Wide bbox: spans Jesup + Harney (east) + Monroe (northwest) + the connecting river/marsh, for
# sill-finding and any combined-system (not Jesup-alone) analysis.
JESUP_WIDE_BBOX = (-81.38, 28.68, -81.00, 28.90)

def jesup_dem_tile(pixel_m=5):
    """Bare-earth 3DEP DEM GeoTIFF path, tight bbox around Lake Jesup, UTM17N (EPSG:32617, true
    square-meter pixels), elevation in METERS (confirmed against USGS's EPQS point-query service
    in explicit feet - raster_value_m * 3.28084 matched EPQS to within ~1% across 4 test points
    spanning near-zero to 50 ft). Returns a local file path (open with rasterio)."""
    return cached_geo_file(f'jesup_dem_{pixel_m}m', lambda: _fetch_3dep_tile(JESUP_TIGHT_BBOX, pixel_m))

def jesup_wide_dem_tile(pixel_m=20):
    """Same as jesup_dem_tile() but spanning Jesup+Harney+Monroe - for sill-finding (see
    check_lake_sill.py) or any analysis of the combined hydraulic system."""
    return cached_geo_file(f'jesup_wide_dem_{pixel_m}m', lambda: _fetch_3dep_tile(JESUP_WIDE_BBOX, pixel_m))

def jesup_nhd_polygon():
    """Lake Jesup's official NHD waterbody polygon (GeoJSON bytes) from USGS's National Map NHD
    MapServer - the lake's mapped/legal extent (~32.6 sq km / 8,058 acres), NOT the same as the
    physically-contiguous flooded extent found via jesup_dem_tile() (the two measure different
    things - see check_lake_sill.py's findings)."""
    def _fetch():
        params = {
            'where': "GNIS_NAME = 'Lake Jesup'", 'outFields': 'GNIS_NAME,AREASQKM',
            'returnGeometry': 'true', 'outSR': '4326', 'f': 'geojson',
        }
        url = ('https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer/12/query?' +
               urllib.parse.urlencode(params))
        return _fetch_url(url, timeout=30)
    return cached_geo_file('jesup_nhd_polygon', _fetch, ext='geojson')

def pdsi_fl03():
    """Monthly Palmer Drought Severity Index for FL climate division 03 (North Central - covers
    Seminole County/Soldier Creek's watershed), from NOAA NCEI's climdiv archive. Returns
    {(year, month): value}. Used by pdsi_interaction_test.py and soldier_creek_pdsi_test.py - was
    duplicated in both before this moved here. Cached via cached_blob - immutable monthly
    history, no incremental parameter."""
    def _raw():
        req = urllib.request.Request('https://www.ncei.noaa.gov/pub/data/cirs/climdiv/',
                                      headers={'User-Agent': 'research'})
        listing = _retry(lambda: urllib.request.urlopen(req, timeout=30).read().decode())
        fname = re.search(r'(climdiv-pdsidv-v1\.0\.0-\d+)', listing).group(1)
        req2 = urllib.request.Request(f'https://www.ncei.noaa.gov/pub/data/cirs/climdiv/{fname}',
                                       headers={'User-Agent': 'research'})
        text = _retry(lambda: urllib.request.urlopen(req2, timeout=60).read().decode())
        out = {}
        for line in text.splitlines():
            code = line[:10]
            if code[:2] != '08' or code[2:4] != '03':
                continue
            year = int(code[6:10])
            for month, v in enumerate(line[10:].split(), start=1):
                v = float(v)
                if v > -99:
                    out[f'{year}-{month:02d}'] = v
        return out
    raw = cached_blob('pdsi_fl03', _raw, max_age_days=30)
    return {tuple(int(p) for p in k.split('-')): v for k, v in raw.items()}

def _datetime_dict_path(name):
    return os.path.join(SERIES_DIR, f'{name}_6h.json')

def cached_datetime_dict(name, fetch_fn, start, overlap=datetime.timedelta(hours=18),
                          max_age=datetime.timedelta(hours=6)):
    """{datetime: value} cache, for predict_jesup_personal2.py's 6-hour-binned `fetch_*_6h`
    functions - the same fetch-the-gap-only idea as cached_date_dict, but keyed by full datetime
    (not date) since these are sub-daily bins. `fetch_fn(start_dt) -> {datetime: value}`. Loads the
    cache; if its newest key is already within `max_age` of now, returns it as-is (no fetch at
    all); otherwise fetches from `(newest_cached_key - overlap)` through now (or from `start` on a
    cold cache), merges, persists. `start`: a datetime or ISO datetime string - the earliest key
    ever wanted, used only when the cache is empty."""
    path = _datetime_dict_path(name)
    try:
        with open(path) as f:
            raw = json.load(f)
        cached = {datetime.datetime.fromisoformat(k): v for k, v in raw.items()}
    except (FileNotFoundError, json.JSONDecodeError):
        cached = {}

    now = datetime.datetime.now()
    if cached and max(cached) >= now - max_age:
        return cached
    fetch_start = (max(cached) - overlap) if cached else (
        start if isinstance(start, datetime.datetime) else datetime.datetime.fromisoformat(start))

    fresh = fetch_fn(fetch_start)
    merged = dict(cached)
    merged.update(fresh)
    with open(path, 'w') as f:
        json.dump({k.isoformat(): v for k, v in merged.items()}, f)
    return merged

# ---------------------------------------------------------------------------
# Harney / Monroe / Jesup - current + historical levels
# ---------------------------------------------------------------------------
def _fetch_usgs_iv(site, parm, start_dt):
    """Native-datum (datetime, value) tuples from USGS's instantaneous-value JSON (WaterML)
    endpoint, oldest first - the one shared implementation every Harney/Monroe consumer now goes
    through (previously duplicated independently in build_correction_charts.fetch_actual_series and
    build_trend_charts' own wrapper)."""
    days = max(1, (datetime.datetime.now(datetime.timezone.utc) - start_dt).days + 2)
    url = f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd={parm}&period=P{days}D&format=json'
    raw = json.loads(_retry(lambda: _fetch_url(url, timeout=60)))
    out = []
    for ts in raw.get('value', {}).get('timeSeries', []):
        for row in ts.get('values', [{}])[0].get('value', []):
            v = row.get('value')
            if v in (None, '', 'Ice', 'Eqp'):
                continue
            dt = datetime.datetime.fromisoformat(row['dateTime']).astimezone(datetime.timezone.utc)
            if dt < start_dt:
                continue
            out.append((dt, float(v)))
    out.sort()
    return out

# --- Cross-lake outlier rejection -------------------------------------------------------------
# Replaces an earlier Jesup-only rate/jump rule (compare each new point to the last ACCEPTED one,
# capped at a hard 1.0 ft ceiling - see git history) with a general "2 of 3 votes" check: the
# Harney<->Monroe<->Jesup translation formula (predict_jesup_crest.predict/invert_harney/
# invert_monroe) ties all three lakes together, so any ONE reading that disagrees with what the
# OTHER TWO imply about it is almost certainly the bad one - drop it, use the formula's own implied
# value instead. Built in response to a live incident: Jesup's SJRWMD gauge came back online after a
# ~30-hour outage with two consistent-with-EACH-OTHER but ~1.4 ft too-high readings, which the old
# rate-based rule only barely caught (and only because it also depended on elapsed time since the
# last good point, not on whether the VALUE itself made physical sense).
#
# Thresholds calibrated from the real 30-year Harney/Monroe/Jesup daily-mean record
# (calibrate_thresholds.py-style analysis over jesup_harney_merged.csv + monroe_dv.rdb, 1996-2026,
# n=10855 days, NAVD88) by actually computing each direction's residual - not guessed:
#   - Jesup vs predict(harney, monroe):       mean|resid|=0.12, worst-ever=0.75 ft (Ian 2022-09-29)
#   - Monroe vs invert_monroe(harney, jesup):  mean|resid|=0.18, worst-ever=1.04 ft (same date)
#   - Harney vs invert_harney(monroe, jesup):  mean|resid|=0.46, worst-ever=2.53 ft (same date)
# Harney's own column is NOT a typo - BETA_HARNEY is small (0.255 vs Monroe's 0.654), so solving the
# formula for harney divides by that small coefficient and amplifies perfectly ordinary day-to-day
# model noise by ~4x (confirmed: the SAME dates that are Jesup's/Monroe's worst-ever residuals are
# also Harney's, just scaled up). A threshold tight enough to meaningfully catch a bad HARNEY
# reading would misfire constantly on completely normal data, so its threshold is deliberately wide
# - this is a coarse, last-resort net for a genuinely nonsensical Harney value, not a sensitive
# detector the way the Jesup/Monroe checks are. Each threshold below is set just above that
# direction's actual worst-case-in-30-years residual (with margin), comfortably below the ~1.4 ft
# live incident that motivated this.
JESUP_RESIDUAL_THRESHOLD_FT = 0.9
MONROE_RESIDUAL_THRESHOLD_FT = 1.2
HARNEY_RESIDUAL_THRESHOLD_FT = 3.0

def _formula_corrected(series, other_a, other_b, implied_fn, threshold):
    """series: the (datetime, value) list to validate, oldest first. other_a/other_b: the other
    two lakes' (datetime, value) series - at each of `series`'s own timestamps, the nearest-in-time
    point from each is fed through `implied_fn(nearest_a, nearest_b)` to get what this lake's
    reading SHOULD be; whenever the actual reading disagrees by more than `threshold`, it's replaced
    with the formula-implied value instead of dropped outright, so every timestamp series already
    has stays populated. No-ops (returns `series` unchanged) if either cross-check input is empty -
    e.g. Jesup's SJRWMD feed being down must never block Harney/Monroe, which this project's whole
    offline-gauge fallback depends on staying available precisely when Jesup's own gauge is not."""
    if not other_a or not other_b:
        return series
    out = []
    for t, v in series:
        implied = implied_fn(_nearest_value(other_a, t), _nearest_value(other_b, t))
        out.append((t, implied if abs(v - implied) > threshold else v))
    return out

_raw_lake_cache = {}

def _harney_raw():
    if 'h' not in _raw_lake_cache:
        series = cached_series('harney_native', lambda start: _fetch_usgs_iv('02234000', '00065', start), retention_days=LONG_RETENTION_DAYS)
        _raw_lake_cache['h'] = [(t, v - HARNEY_NAVD88_OFFSET) for t, v in series]
    return _raw_lake_cache['h']

def _monroe_raw():
    if 'm' not in _raw_lake_cache:
        series = cached_series('monroe_native', lambda start: _fetch_usgs_iv('02234500', '00065', start), retention_days=LONG_RETENTION_DAYS)
        _raw_lake_cache['m'] = [(t, v - MONROE_NAVD88_OFFSET) for t, v in series]
    return _raw_lake_cache['m']

def _jesup_raw_safe():
    """Never raises - see _formula_corrected's docstring for why a Jesup fetch failure must not be
    allowed to take Harney/Monroe down with it. jesup_series() itself (below) still surfaces a real
    Jesup-fetch failure to ITS OWN caller; this copy is only ever used as cross-check input."""
    if 'j' not in _raw_lake_cache:
        try:
            _raw_lake_cache['j'] = sorted(cached_series('jesup', _fetch_jesup_raw, retention_days=LONG_RETENTION_DAYS))
        except Exception as e:
            import logging
            logging.error(f'Jesup raw fetch failed (series treated as empty): {type(e).__name__}: {e}')
            print(f'WARNING: Jesup raw fetch failed: {type(e).__name__}: {e}', file=sys.stderr)
            _raw_lake_cache['j'] = []
    return _raw_lake_cache['j']

_cross_validated_cache = None

def _cross_validated():
    """Returns (harney, monroe, jesup) NAVD88 series, each corrected per _formula_corrected().
    Sequenced Jesup-first: Harney/Monroe's continuous USGS telemetry has never shown the
    wakes-up-with-a-bad-reading failure mode that prompted this whole mechanism, while Jesup's
    SJRWMD telemetry demonstrably has - so Jesup is checked against the as-yet-unvalidated raw
    Harney/Monroe first, then Harney and Monroe are each checked against each other plus the
    now-validated Jesup (not the raw one), so a bad Jesup point can't loop back and falsely
    implicate a perfectly good Harney/Monroe reading. (A genuinely bad Harney or Monroe reading at
    the same moment Jesup also happens to look wrong isn't disambiguated by this - not a scenario
    this project's live history has ever actually produced.)"""
    global _cross_validated_cache
    if _cross_validated_cache is None:
        import predict_jesup_crest as p  # local import - see jesup_with_fallback()'s own note
        h, m, j = _harney_raw(), _monroe_raw(), _jesup_raw_safe()
        j_fixed = _formula_corrected(j, h, m, p.predict, JESUP_RESIDUAL_THRESHOLD_FT)
        h_fixed = _formula_corrected(h, m, j_fixed, p.invert_harney, HARNEY_RESIDUAL_THRESHOLD_FT)
        m_fixed = _formula_corrected(m, h_fixed, j_fixed, p.invert_monroe, MONROE_RESIDUAL_THRESHOLD_FT)
        _cross_validated_cache = (h_fixed, m_fixed, j_fixed)
    return _cross_validated_cache

def harney_series(navd88=True):
    """Native-datum offset applied (or not) at read time, same as before - but the series itself
    now comes out of _cross_validated() rather than straight off the disk cache."""
    h, _m, _j = _cross_validated()
    return h if navd88 else [(t, v + HARNEY_NAVD88_OFFSET) for t, v in h]

def monroe_series(navd88=True):
    _h, m, _j = _cross_validated()
    return m if navd88 else [(t, v + MONROE_NAVD88_OFFSET) for t, v in m]

def latest_harney(navd88=True):
    return harney_series(navd88)[-1][1]

def latest_monroe(navd88=True):
    return monroe_series(navd88)[-1][1]

# --- Jesup (SJRWMD telemetry) - Zarr/Blosc/LZ4 decode, the sole copy (previously duplicated
# nearly-identically between latest_jesup_level() and fetch_jesup_series() in predict_jesup_crest.py)

def _lz4_decompress(data, expected):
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

def _blosc_decompress(blob):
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
            chunk = blob[pos:pos+length]; pos += length
            shuffled.extend(chunk if length == part_size else _lz4_decompress(chunk, part_size))
        unshuffled = bytearray(size)
        for byte in range(typesize):
            unshuffled[byte::typesize] = shuffled[byte*(size//typesize):(byte+1)*(size//typesize)]
        result.extend(unshuffled)
    return result

_JESUP_BASE = 'https://mdp.sjrwmd.com/data/internet/timeseries/00141/SW_00141_LJESOV/Water_Level/Cmd_E/'

def _fetch_jesup_raw(start_dt):
    """Real Lake Jesup level readings (NAVD88, SJRWMD telemetry) from start_dt through now, walking
    backward across as many Zarr chunks as needed. Returns (datetime, height) tuples, oldest first,
    BEFORE cross-lake outlier correction (applied by the caller, jesup_series(), via
    _cross_validated())."""
    def sjrwmd_fetch(path):
        return _fetch_url(_JESUP_BASE + path, timeout=30)

    tm = json.loads(sjrwmd_fetch('time/.zarray'))
    n = tm['shape'][0]; size = tm['chunks'][0]
    last_chunk, last_offset = divmod(n - 1, size)
    start_ts = start_dt.timestamp()
    out = []
    chunk = last_chunk
    while chunk >= 0:
        times = _blosc_decompress(sjrwmd_fetch('time/' + str(chunk)))
        values = _blosc_decompress(sjrwmd_fetch('data/' + str(chunk) + '.0'))
        hi = last_offset if chunk == last_chunk else size - 1
        reached_start = False
        for i in range(hi, -1, -1):
            t = struct.unpack_from('<i', times, i*4)[0]
            height, quality = struct.unpack_from('<dd', values, i*16)
            if t <= 0 or not math.isfinite(height) or quality == 0:
                continue
            if t < start_ts:
                reached_start = True
                break
            out.append((datetime.datetime.fromtimestamp(t, datetime.timezone.utc), height))
        if reached_start:
            break
        chunk -= 1
    out.sort()
    return out

def jesup_series():
    """Cross-validated Jesup level series (already NAVD88 - SJRWMD reports it directly, no
    native/NAVD88 distinction exists here unlike Harney/Monroe). Comes out of _cross_validated()
    (see above), applied on every read (not just at raw-fetch time) so a bad reading that entered
    the cache before this protection existed - or any way other than through this function - still
    gets cleaned up."""
    _h, _m, j = _cross_validated()
    return j

def latest_jesup():
    return jesup_series()[-1][1]

# --- Jesup offline-gauge fallback (moved verbatim from build_trend_charts.py) ---
JESUP_OFFLINE_GAP = datetime.timedelta(hours=2)  # SJRWMD normally posts hourly; one missed update
                                                   # could just be ordinary lag, two+ is a real gap
ESTIMATED_COLOR = (168, 124, 24)  # muted amber - distinct from every lake's own categorical color

_nearest_keys = {}

def _nearest_value(series, dt_utc):
    """Nearest-in-time value. Series are sorted, so bisect (O(log n)) - the old linear scan per point was
    quadratic and too slow once the lake caches hold 150 days."""
    import bisect
    key = id(series)
    ent = _nearest_keys.get(key)
    if ent is None or ent[0] is not series or ent[2] != len(series):
        ent = (series, [tv[0].astimezone(datetime.timezone.utc) for tv in series], len(series))
        if len(_nearest_keys) > 8:
            _nearest_keys.clear()
        _nearest_keys[key] = ent
    ts = ent[1]
    i = bisect.bisect_left(ts, dt_utc)
    c = [j for j in (i - 1, i) if 0 <= j < len(ts)]
    return series[min(c, key=lambda j: abs((ts[j] - dt_utc).total_seconds()))][1]

def jesup_with_fallback():
    """Returns (datetime, height_ft, is_estimated) triples - real SJRWMD readings, plus Harney+
    Monroe translation-formula estimates (bias-corrected against the real reading right before
    each gap) for EVERY stretch - not just the trailing one still in progress - where consecutive
    real readings are more than JESUP_OFFLINE_GAP apart, through to the live trailing edge (now).
    Harney/Monroe telemetry essentially never goes offline the way Jesup's own gauge apparently can.

    Originally only ever extended the LAST real point forward to "now" - correct while an outage
    was still ongoing, but once the gauge recovers, that single-point design stopped covering the
    outage window itself: a chart generated AFTER recovery showed a silent gap (no real data, no
    estimate either) for the whole stretch the gauge was down, instead of the amber Harney+Monroe
    estimate it should always show there. Caught live from an actual ~30h outage whose recovery
    chart was missing nearly the entire gap. Each gap gets its OWN local bias (anchored to the real
    reading immediately before THAT gap) rather than one global bias, since the Harney/Monroe-to-
    Jesup relationship can drift across days of different conditions."""
    import predict_jesup_crest as p  # local import - predict_jesup_crest imports this module, so
                                      # this stays a function-local reference, not a module-level
                                      # cycle (predict_jesup_crest.py is fully loaded by the time any
                                      # function here is actually called).
    real = jesup_series()
    if not real:
        return []
    h_series, m_series = harney_series(navd88=True), monroe_series(navd88=True)

    def estimate_span(anchor_t_utc, anchor_v, end_t_utc):
        """Harney+Monroe estimates, bias-corrected against (anchor_t_utc, anchor_v), for every
        Harney reading strictly after anchor_t_utc and at/before end_t_utc. [] if Harney/Monroe
        aren't available (never lets that block the real points from still being returned)."""
        if not h_series or not m_series:
            return []
        bias = anchor_v - p.predict(_nearest_value(h_series, anchor_t_utc), _nearest_value(m_series, anchor_t_utc))
        span = []
        for t, h in h_series:
            t_utc = t.astimezone(datetime.timezone.utc)
            if t_utc <= anchor_t_utc or t_utc > end_t_utc:
                continue
            span.append((t, p.predict(h, _nearest_value(m_series, t_utc)) + bias, True))
        return span

    out = [(real[0][0], real[0][1], False)]
    for (prev_t, prev_v), (t, v) in zip(real, real[1:]):
        prev_t_utc, t_utc = prev_t.astimezone(datetime.timezone.utc), t.astimezone(datetime.timezone.utc)
        if t_utc - prev_t_utc > JESUP_OFFLINE_GAP:
            out.extend(estimate_span(prev_t_utc, prev_v, t_utc))
        out.append((t, v, False))

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    last_t, last_v = real[-1]
    last_t_utc = last_t.astimezone(datetime.timezone.utc)
    if now_utc - last_t_utc > JESUP_OFFLINE_GAP:
        out.extend(estimate_span(last_t_utc, last_v, now_utc))
    return out

# ---------------------------------------------------------------------------
# Jesup-basin rainfall (Open-Meteo) - trailing/historical observations cached; the forecast half
# is NOT cached (it's a forecast, changes every call, must always be fresh).
# ---------------------------------------------------------------------------
JESUP_RAIN_LAT, JESUP_RAIN_LON = 28.717047, -81.16437  # same coords baked into jesup_rainfall_daily.json

def _fetch_rain_archive(start_dt):
    start_date = start_dt.date().isoformat()
    end_date = datetime.date.today().isoformat()
    url = (f'https://archive-api.open-meteo.com/v1/archive?latitude={JESUP_RAIN_LAT}&longitude={JESUP_RAIN_LON}'
           f'&start_date={start_date}&end_date={end_date}&daily=precipitation_sum&timezone=UTC')
    data = json.loads(_fetch_url(url, timeout=30))
    out = []
    for t, mm in zip(data['daily']['time'], data['daily']['precipitation_sum']):
        if mm is None:
            continue
        dt = datetime.datetime.fromisoformat(t).replace(tzinfo=datetime.timezone.utc)
        out.append((dt, mm / 25.4))
    return out

def jesup_rain_recent():
    """Cached trailing daily rainfall (inches) at the Jesup-basin coords - (datetime, value) tuples,
    oldest first. Same source/coords as jesup_rainfall_daily.json, so historical and live rainfall
    are apples-to-apples."""
    return cached_series('jesup_rain_recent', _fetch_rain_archive, retention_days=35)

def jesup_rain_forecast(days=7):
    """NOT cached - a forecast, must always be fresh. Returns {date: inches}."""
    url = (f'https://api.open-meteo.com/v1/forecast?latitude={JESUP_RAIN_LAT}&longitude={JESUP_RAIN_LON}'
           f'&daily=precipitation_sum&forecast_days={days}&timezone=UTC')
    data = json.loads(_fetch_url(url, timeout=30))
    return {datetime.date.fromisoformat(t): mm / 25.4
            for t, mm in zip(data['daily']['time'], data['daily']['precipitation_sum']) if mm is not None}

# ---------------------------------------------------------------------------
# HEFS forecast-uncertainty chart (images) - one disk-cached PNG + decode per real issuance
# ---------------------------------------------------------------------------
def _hefs_path(lid, issued_iso):
    return os.path.join(HEFS_DIR, f'{lid}_{issued_iso.replace(":", "-")}.png')

def hefs_png_path(lid, issued_iso):
    """Public accessor for the on-disk path hefs_png_bytes() caches to - callers that need the real
    PNG file itself (e.g. build_correction_charts.py's overlay rendering, which opens it directly
    with PIL) rather than just its decoded points."""
    return _hefs_path(lid, issued_iso)

def hefs_png_bytes(lid, issued_iso):
    """Raw PNG bytes for an EXACT issuance - reads from disk if already fetched this issuance
    (a HEFS chart never changes once published), else fetches live and saves. One fetch per real
    issuance, shared by every consumer (previously downloaded independently by
    build_fan_chart_data.py's HEFS parse, build_correction_charts.archive_current_png(), and
    build_correction_charts.fetch_gauge_hefs() - up to 3x per cycle for the identical PNG)."""
    path = _hefs_path(lid, issued_iso)
    if os.path.exists(path):
        with open(path, 'rb') as f:
            return f.read()
    url = f'https://water.noaa.gov/resources/probabilistic/short_term/{lid}.shortrange.hefs.png'
    try:
        data = _fetch_url(url, timeout=30, headers={'User-Agent': 'Mozilla/5.0'})
    except Exception as e:
        # Re-raised as hefs_parse.ParseError, not left as a raw URLError/OSError - callers
        # (build_fan_chart_data.py, build_correction_charts.py) catch ParseError specifically to
        # fall back gracefully to a model-based curve/the generated chart; the original
        # hefs_parse.fetch_hefs_points() always raised this same type on a fetch failure, and this
        # wrapper needs to honor that same contract, not just the success path.
        raise hefs_parse.ParseError(f'failed to fetch HEFS chart: {e}')
    with open(path, 'wb') as f:
        f.write(data)
    return data

_flood_categories_cache = {}

def flood_categories(lid):
    if lid not in _flood_categories_cache:
        _flood_categories_cache[lid] = hefs_parse.fetch_flood_categories(lid)
    return _flood_categories_cache[lid]

def hefs_points(lid, issued_iso):
    """Decoded (date, p05, median, p95) tuples for an exact issuance - see hefs_png_bytes()."""
    data = hefs_png_bytes(lid, issued_iso)
    w, h, px = hefs_parse.decode_png(data)
    issued_dt = datetime.datetime.fromisoformat(issued_iso.replace('Z', '+00:00'))
    return hefs_parse.hefs_points_from_pixels(w, h, px, flood_categories(lid), issued_dt)

def prune_hefs_archive(lid, keep_isos):
    """Keeps only the archived PNGs still needed (a cycle's own chart + whatever the previous
    cycle might still want), deletes everything else for this gauge."""
    keep = {iso.replace(':', '-') for iso in keep_isos}
    prefix = f'{lid}_'
    import glob
    for fn in glob.glob(os.path.join(HEFS_DIR, f'{prefix}*.png')):
        base = os.path.basename(fn)[len(prefix):-4]
        if base not in keep:
            os.remove(fn)

# ---------------------------------------------------------------------------
# Shared historical reference datasets - self-extending (see bug below), cached via
# cached_date_dict so every consumer gets fresh data without needing its own refresh step.
#
# BUG FOUND AND FIXED (user: "fix whatever bug is causing emails not to save date in the data
# system"): the live email/forecast pipeline WAS correctly saving fresh data all along - via
# harney_series()/monroe_series()/jesup_with_fallback() above, whose cache/series/*.json files
# are genuinely current (confirmed live through the day this was found). The bug was elsewhere:
# jesup_harney_daily()/harney_daily()/monroe_daily() below instead read straight from static
# files (jesup_harney_merged.csv, monroe_dv.rdb) that were baked ONCE, long ago, with no fetch
# logic and no connection to the live pipeline at all - nothing had ever extended them since.
# Every consumer of these three functions (build_jeffrey_predictor.py, chart_markers.py,
# build_fan_chart_data.py, backtest_personal2.py, and others) was silently working off data that
# could be weeks stale, with no error or warning, since a `{date: value}` dict with a few hundred
# complete historical rows looks perfectly valid even when nothing current has been added. Fixed
# by extending each: seed once from the static file (deep history, no network cost - a local file
# read), then self-extend live via cached_date_dict past wherever the static file stops, exactly
# the same discipline every other live series in this module already follows. The static files
# remain as a bootstrap seed, not an ongoing dependency.
# ---------------------------------------------------------------------------
_SEED_DIR = os.path.dirname(os.path.abspath(__file__))

def _seed_from_csv(column):
    seed = {}
    with open(os.path.join(_SEED_DIR, 'jesup_harney_merged.csv'), newline='') as f:
        for row in csv.DictReader(f):
            if row[column]:
                seed[datetime.date.fromisoformat(row['date'])] = float(row[column])
    return seed

def _fetch_usgs_dv(site, parm, start_date):
    """USGS daily-value (dv) service, JSON - same convention as _fetch_usgs_iv above, just the
    daily product instead of instantaneous. {date: value}, native datum (no offset applied)."""
    end_date = datetime.datetime.now().date()
    url = (f'https://waterservices.usgs.gov/nwis/dv/?sites={site}&parameterCd={parm}'
           f'&startDT={start_date.isoformat()}&endDT={end_date.isoformat()}&format=json')
    raw = json.loads(_retry(lambda: _fetch_url(url, timeout=30)))
    out = {}
    for ts in raw.get('value', {}).get('timeSeries', []):
        for row in ts.get('values', [{}])[0].get('value', []):
            v = row.get('value')
            if v in (None, '', 'Ice', 'Eqp'):
                continue
            out[datetime.date.fromisoformat(row['dateTime'][:10])] = float(v)
    return out

def jesup_harney_daily():
    """{date: jesup_level_ft NAVD88} - seeded from jesup_harney_merged.csv's own
    jesup_water_level_ft column (deep history), self-extended live past the file's last date using
    jesup_with_fallback()'s own real/estimated-fallback series (daily MEAN) - the same gauge-
    offline-estimate-from-the-other-lakes behavior used everywhere else in this project, not left
    as a gap. The live extension's own daily-mean convention is a deliberate, clearly-documented
    choice, not an attempt to reverse-engineer the static file's original (undocumented, and not
    reproducible from a simple mean or any single hourly snapshot - checked directly) convention."""
    def fetch(start):
        seed = {d: v for d, v in _seed_from_csv('jesup_water_level_ft').items() if d >= start}
        daily_live = {}
        for dt, v, est in jesup_with_fallback():
            d = dt.date()
            if d >= start:
                daily_live.setdefault(d, []).append(v)
        seed.update({d: sum(vs) / len(vs) for d, vs in daily_live.items()})
        return seed
    return cached_date_dict('jesup_harney_daily_live', fetch, start=datetime.date(1996, 1, 1))

def harney_daily():
    """{date: harney_level_ft NAVD88} - seeded from jesup_harney_merged.csv's own
    harney_gage_height_ft column (NATIVE gage height, shifted to NAVD88), self-extended live via
    USGS's own dv (daily-value) service past the file's last date. Added originally for
    build_jeffrey_predictor.py's curve-matching, which needs each historical storm's own Harney
    trajectory, not just Jesup's."""
    def fetch(start):
        seed = {d: v - HARNEY_NAVD88_OFFSET for d, v in _seed_from_csv('harney_gage_height_ft').items() if d >= start}
        live = _fetch_usgs_dv('02234000', '00065', max(start, max(seed, default=start)))
        seed.update({d: v - HARNEY_NAVD88_OFFSET for d, v in live.items()})
        return seed
    return cached_date_dict('harney_daily_live', fetch, start=datetime.date(1996, 1, 1))

def _load_dv_simple(path, col_idx=3):
    """Same USGS daily-value RDB parse fit_navd88_coefficients.py's own load_dv_simple() uses -
    duplicated rather than imported (that script is a one-off research script, not a shared
    module)."""
    out = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or not line.strip():
                continue
            parts = line.rstrip('\n').split('\t')
            if parts[0] == 'agency_cd' or parts[1] == '15s':
                continue
            date, val = parts[2], parts[col_idx]
            if val == '':
                continue
            try:
                out[datetime.date.fromisoformat(date)] = float(val)
            except ValueError:
                pass
    return out

def monroe_daily():
    """{date: monroe_level_ft NAVD88} - seeded from monroe_dv.rdb (USGS daily-value RDB, native
    gage height, shifted to NAVD88 - deep history), self-extended live via USGS's dv service past
    the file's last date, same fix as harney_daily()/jesup_harney_daily() above. Added originally
    for build_jeffrey_predictor.py's curve-matching."""
    def fetch(start):
        seed = {d: v - MONROE_NAVD88_OFFSET for d, v in _load_dv_simple(os.path.join(_SEED_DIR, 'monroe_dv.rdb')).items() if d >= start}
        live = _fetch_usgs_dv('02234500', '00065', max(start, max(seed, default=start)))
        seed.update({d: v - MONROE_NAVD88_OFFSET for d, v in live.items()})
        return seed
    return cached_date_dict('monroe_daily_live', fetch, start=datetime.date(1996, 1, 1))

_jesup_rainfall_daily_cache = None

def jesup_rainfall_daily():
    """{date: rain_in} from jesup_rainfall_daily.json (mm -> in) - memoized."""
    global _jesup_rainfall_daily_cache
    if _jesup_rainfall_daily_cache is None:
        raw = json.load(open('jesup_rainfall_daily.json'))
        _jesup_rainfall_daily_cache = {
            datetime.date.fromisoformat(t): mm / 25.4
            for t, mm in zip(raw['daily']['time'], raw['daily']['precipitation_sum']) if mm is not None
        }
    return _jesup_rainfall_daily_cache

# The 7 hand-curated named-storm peaks (ft, NAVD88) - single authoritative copy, replacing
# chart_markers.py's duplicated NAMED_STORM_PEAKS and build_fan_chart_data.py's STORM_PEAKS (that
# script's own auto-detection logic for newly-crested events stays there, genuinely specific to it).
NAMED_STORM_PEAKS = [
    {'label': 'Frances 2004', 'value': 6.01},
    {'label': 'Jeanne 2004', 'value': 6.70},
    {'label': 'TS Fay 2008', 'value': 7.52},
    {'label': 'Irma 2017', 'value': 7.00},
    {'label': 'Ian 2022', 'value': 8.74},
    {'label': 'Nicole 2022', 'value': 6.63},
    {'label': 'Milton 2024', 'value': 6.75},
]

# ---------------------------------------------------------------------------
# NWS deterministic forecast - thin memoized passthrough (no duplication exists today, but
# centralizes forecast access per explicit request: "might make sense to put forecasts... in there too")
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Feeder-creek discharge (Gee, Soldier, Howell, Econlockhatchee) - 6-hour-mean cache, same
# shape/convention as predict_jesup_personal2.py's fetch_*_6h functions, extended here per
# explicit user request after a one-off research script (fetch_creek_6h.py) fetched year-by-year
# but only wrote to disk once per SITE, after that site's entire multi-decade loop finished - a
# crash, kill, or unrecoverable 429 partway through would have silently discarded everything
# fetched so far for that site. cached_datetime_dict already persists after every call; the fix
# here is making each call small (one year, not 40) so "every call" means real, frequent
# checkpoints during a long historical backfill, not just one checkpoint at the very end.
def _fetch_creek_discharge_chunk(site):
    def _raw(start_dt):
        end_dt = min(start_dt + datetime.timedelta(days=366), datetime.datetime.now())
        url = (f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd=00060'
               f'&startDT={start_dt.date().isoformat()}&endDT={end_dt.date().isoformat()}&format=json')
        raw = json.loads(_fetch_url(url, timeout=60))
        readings = {}
        for ts in raw.get('value', {}).get('timeSeries', []):
            for row in ts.get('values', [{}])[0].get('value', []):
                v = row.get('value')
                if v in (None, '', 'Ice', 'Eqp'):
                    continue
                dt_local = datetime.datetime.fromisoformat(row['dateTime'])
                dt = dt_local.astimezone(datetime.timezone.utc).replace(tzinfo=None)
                readings[dt] = float(v)
        bins = {}
        for dt, v in readings.items():
            bin6 = dt.replace(hour=(dt.hour // 6) * 6, minute=0, second=0, microsecond=0)
            bins.setdefault(bin6, []).append(v)
        result = {dt: sum(vs) / len(vs) for dt, vs in bins.items()}
        # A chunk with a genuine multi-month/year gauge outage can fail to advance the cache even
        # when `result` ISN'T empty - real incident, not hypothetical (Econlockhatchee: the gauge's
        # iv record genuinely stops cold on 1998-10-01, and every subsequent one-year window's
        # response is a handful of readings AT OR BEFORE that same date - echoes of the same
        # already-cached tail, not new data). cached_datetime_dict advances purely by `max(cached)`,
        # so a chunk whose own readings never reach past the already-cached max re-requests the
        # identical window forever (an earlier version of this fix only guarded the fully-empty
        # case, which this isn't - still an infinite loop in production). Unconditionally guarantee
        # forward progress by `setdefault`-ing a None sentinel at the chunk's own requested end
        # boundary - every consumer in this project already skips None/''/'Ice'/'Eqp' values as a
        # matter of course (see the loop just above), so this costs nothing downstream. `setdefault`
        # (not a plain assignment) so a chunk that genuinely HAS a real reading at that exact bin
        # keeps it instead of being clobbered by the sentinel.
        end_bin = end_dt.replace(hour=(end_dt.hour // 6) * 6, minute=0, second=0, microsecond=0)
        result.setdefault(end_bin, None)
        return result
    return _raw

CREEK_SITES = {'gee': '02234400', 'soldier': '02234384', 'howell': '02234344', 'econ': '02233500'}

def creek_discharge_6h(name, start):
    """{datetime: discharge_cfs} 6-hour-mean cache for one feeder-creek gauge (name in CREEK_SITES).
    One call = one year (or less) fetched and immediately persisted via cached_datetime_dict - see
    module comment above for why that granularity matters. A full historical backfill needs this
    called repeatedly until its result's newest key reaches 'now' (see backfill_creek_6h.py); every
    later caller (including live use) just gets the already-cached history plus whatever single
    small gap has opened since, same as harney_series()/monroe_series() etc."""
    return cached_datetime_dict(f'{name}_discharge', _fetch_creek_discharge_chunk(CREEK_SITES[name]),
                                 start=start, overlap=datetime.timedelta(hours=18),
                                 max_age=datetime.timedelta(hours=6))

_nws_forecast_cache = {}

def nws_forecast(lid, navd88_offset=0.0):
    import predict_jesup_crest as p  # local import - see jesup_with_fallback()'s own note
    key = (lid, navd88_offset)
    if key not in _nws_forecast_cache:
        _nws_forecast_cache[key] = p.nws_forecast(lid, navd88_offset=navd88_offset)
    return _nws_forecast_cache[key]
