#!/usr/bin/env python3
"""fetch_jesup_level.py - standalone Lake Jesup water-level reading.

Self-contained, stdlib-only (same convention as flood_alert_standalone_long.py - must stay
copy/paste-portable with no imports from the rest of this project).

Prefers the real SJRWMD telemetry reading. Falls back to a Harney+Monroe translation-formula
estimate whenever the real reading is either implausible (disagrees with what Harney+Monroe
jointly imply about it by more than JESUP_RESIDUAL_THRESHOLD_FT - the same cross-lake "2 of 3
votes" check used throughout this project; see data_store.py for the live incident and 30-year
residual calibration behind it) or stale (SJRWMD gauge hasn't reported in over JESUP_OFFLINE_GAP).
An implausible reading is ignored outright (it's not trustworthy enough to anchor anything); a
stale-but-plausible last reading is used to bias-correct the live estimate, the same way
data_store.jesup_with_fallback() bridges a real telemetry outage.
"""
import concurrent.futures
import datetime
import json
import math
import os
import shlex
import struct
import sys
import time
import urllib.error
import urllib.request


# ---------------------------------------------------------------------------
# Progress reporting for a-Shell's "execute long" mode - verbatim convention from
# flood_alert_standalone_long.py (see that file's module docstring for the full on-device
# discovery story: must be `progress <value>/1000 "<label>"` via os.system from the MAIN thread,
# called at least once every 30s or iOS kills the task). Every step here is quick (plain HTTP
# fetches, no multi-second model run), so unlike that file this never needs the background-thread/
# future-polling machinery - a single `_report()` call bracketing each fetch is enough to keep the
# heartbeat well under the 30s window. Harmless wherever `progress` isn't on PATH (e.g. this
# desktop project) - the call silently no-ops instead of crashing the real reading.
# ---------------------------------------------------------------------------
def report_progress(fraction, label):
    command = shlex.join(["progress", fraction, label])
    return os.system(f"{command} > /dev/null 2>&1")


def _report(pct, label):
    try:
        report_progress(f"{max(1, min(1000, int(pct)))}/1000", label)
    except Exception:
        pass


BASE = (
    "https://mdp.sjrwmd.com/data/internet/timeseries/"
    "00141/SW_00141_LJESOV/Water_Level/Cmd_E/"
)

HARNEY_SITE, HARNEY_NAVD88_OFFSET = '02234000', 1.300
MONROE_SITE, MONROE_NAVD88_OFFSET = '02234500', 0.950

# Translation formula + cross-lake outlier threshold - verbatim from data_store.py /
# flood_alert_standalone_long.py (calibrated from the real 30-year Harney/Monroe/Jesup daily-mean
# record; see those modules for the full derivation and worst-case residuals).
BETA0, BETA_HARNEY, BETA_MONROE, BETA_INTERACTION = (
    -0.04355109920392117, 0.2550947139173086, 0.6537913462343917, 0.00922870017682509)
JESUP_RESIDUAL_THRESHOLD_FT = 0.9
JESUP_OFFLINE_GAP = datetime.timedelta(hours=2)  # SJRWMD normally posts hourly


def predict(harney, monroe):
    return BETA0 + BETA_HARNEY * harney + BETA_MONROE * monroe + BETA_INTERACTION * harney * monroe


def _retry(fn, attempts=4, delay=1.0):
    """Same retry-with-backoff convention used throughout this project's live scripts (see
    data_store._retry). A 429 honors the server's Retry-After header if it sends one; a 5xx backs
    off and retries; any other HTTP error (a real 4xx) raises immediately rather than burning
    attempts."""
    last_exc = None
    for i in range(attempts):
        try:
            return fn()
        except urllib.error.HTTPError as e:
            last_exc = e
            if i == attempts - 1:
                raise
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
                time.sleep(delay * (i + 1))
    raise last_exc


def _fetch_url(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': 'jesup-level (research use)'})
    return _retry(lambda: urllib.request.urlopen(req, timeout=timeout).read())


# ---------------------------------------------------------------------------
# Lake Jesup - SJRWMD Zarr/Blosc/LZ4 telemetry
# ---------------------------------------------------------------------------
def _lz4(data, expected):
    """Decompress a raw LZ4 block."""
    output = bytearray()
    i = 0
    while i < len(data):
        token = data[i]
        i += 1
        literal = token >> 4
        if literal == 15:
            while True:
                n = data[i]
                i += 1
                literal += n
                if n != 255:
                    break
        output.extend(data[i:i + literal])
        i += literal
        if i == len(data):
            break
        offset = data[i] | (data[i + 1] << 8)
        i += 2
        if not offset or offset > len(output):
            raise ValueError("Invalid LZ4 offset")
        length = (token & 15) + 4
        if (token & 15) == 15:
            while True:
                n = data[i]
                i += 1
                length += n
                if n != 255:
                    break
        for _ in range(length):
            output.append(output[-offset])
    if len(output) != expected:
        raise ValueError(f"Unexpected LZ4 block length {len(output)} (expected {expected})")
    return output


def _decompress(blob):
    """Decompress a Blosc-compressed array."""
    version, codec_version, flags, typesize, nbytes, blocksize, cbytes = struct.unpack_from(
        "<BBBBIII", blob)
    if version != 2 or flags != 33 or typesize not in (4, 8) or cbytes != len(blob):
        raise ValueError("Unsupported Blosc format; the source may have changed")

    blocks = (nbytes + blocksize - 1) // blocksize
    result = bytearray()
    for block in range(blocks):
        pos = struct.unpack_from("<I", blob, 16 + block * 4)[0]
        size = min(blocksize, nbytes - block * blocksize)
        # Blosc splits byte-shuffled blocks into one LZ4 stream per byte.
        streams = typesize if size == blocksize else 1
        part_size = size // streams
        shuffled = bytearray()
        for _ in range(streams):
            length = struct.unpack_from("<I", blob, pos)[0]
            pos += 4
            data = blob[pos:pos + length]
            pos += length
            shuffled.extend(data if len(data) == part_size else _lz4(data, part_size))
        unshuffled = bytearray(size)
        for byte in range(typesize):
            unshuffled[byte::typesize] = shuffled[
                byte * (size // typesize):(byte + 1) * (size // typesize)]
        result.extend(unshuffled)
    return result


def fetch_jesup_raw():
    """Most recent USABLE (positive timestamp, finite height, nonzero quality flag) Lake Jesup
    reading. Walks backward across Zarr chunks if the newest chunk's own tail is entirely
    unusable - a fixed-last-chunk-only search can come up empty right after a chunk rollover,
    before any good trailing point exists in the new chunk yet. Returns (datetime_utc, height_ft)."""
    def sjrwmd(path):
        return _fetch_url(BASE + path)

    tm = json.loads(sjrwmd("time/.zarray"))
    n, size = tm["shape"][0], tm["chunks"][0]
    if n <= 0:
        raise ValueError("No Jesup readings available")

    chunk, hi = divmod(n - 1, size)
    while chunk >= 0:
        times = _decompress(sjrwmd("time/" + str(chunk)))
        values = _decompress(sjrwmd("data/" + str(chunk) + ".0"))
        for i in range(hi, -1, -1):
            t = struct.unpack_from("<i", times, i * 4)[0]
            height, quality = struct.unpack_from("<dd", values, i * 16)
            if t > 0 and math.isfinite(height) and quality != 0:
                return datetime.datetime.fromtimestamp(t, datetime.timezone.utc), height
        chunk -= 1
        hi = size - 1

    raise ValueError("No usable Jesup reading found")


# ---------------------------------------------------------------------------
# Harney / Monroe - USGS instantaneous-value WaterML (for the cross-lake check + fallback estimate)
# ---------------------------------------------------------------------------
def fetch_usgs_series(site, navd88_offset, days=3):
    """(datetime_utc, height_ft NAVD88) tuples, oldest first, from USGS's IV JSON endpoint."""
    url = (f"https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd=00065"
           f"&period=P{days}D&format=json")
    raw = json.loads(_fetch_url(url, timeout=60))
    out = []
    for ts in raw.get("value", {}).get("timeSeries", []):
        for row in ts.get("values", [{}])[0].get("value", []):
            v = row.get("value")
            if v in (None, "", "Ice", "Eqp"):
                continue
            dt = datetime.datetime.fromisoformat(row["dateTime"]).astimezone(datetime.timezone.utc)
            out.append((dt, float(v) - navd88_offset))
    if not out:
        raise ValueError(f"no recent readings for site {site}")
    out.sort()
    return out


def _nearest(series, dt_utc):
    return min(series, key=lambda tv: abs((tv[0] - dt_utc).total_seconds()))[1]


def latest_jesup_with_method():
    """Returns (height_ft, datetime_local, method) for the best available Lake Jesup reading.

    True height: the live SJRWMD reading, used as-is, when it's both fresh (reported within
    JESUP_OFFLINE_GAP of now) and plausible (within JESUP_RESIDUAL_THRESHOLD_FT of what live
    Harney+Monroe jointly imply it should be).

    Impossible readings are ignored: a reading that fails the plausibility check isn't trusted for
    anything, including as a bias anchor - the fallback estimate below is used unanchored instead.

    Estimated height (fallback): the Harney+Monroe translation formula evaluated at the current
    moment, bias-corrected against the last real reading at the time it was taken when that
    reading was itself plausible (same approach as data_store.jesup_with_fallback() bridging a
    real telemetry outage) - otherwise used with no bias correction at all.
    """
    _report(100, "Fetching Lake Jesup reading")
    jesup_t, jesup_v = fetch_jesup_raw()
    now = datetime.datetime.now(datetime.timezone.utc)

    # Only need enough USGS history to find the nearest Harney/Monroe point to jesup_t - almost
    # always "just now" (1 day comfortably covers it with margin), but widened to cover a real
    # multi-day SJRWMD outage so the bias anchor is never left out of range. Bounding the request
    # to what's actually needed (instead of always asking for a flat 3 days) keeps the common,
    # fresh-reading case's payload small.
    days = max(1, min(3, (now - jesup_t).days + 1))

    try:
        _report(400, "Fetching Harney/Monroe readings")
        # Run both fetches concurrently - sequential round trips to USGS's waterservices API were
        # the dominant cost next to Jesup's own much lighter Zarr-chunk fetch.
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            harney_future = pool.submit(fetch_usgs_series, HARNEY_SITE, HARNEY_NAVD88_OFFSET, days)
            monroe_future = pool.submit(fetch_usgs_series, MONROE_SITE, MONROE_NAVD88_OFFSET, days)
            harney = harney_future.result()
            monroe = monroe_future.result()
    except Exception:
        # Harney/Monroe being unavailable must never block a perfectly good, fresh true reading -
        # only the cross-lake check and the fallback estimate need them.
        if now - jesup_t <= JESUP_OFFLINE_GAP:
            _report(1000, "Done")
            return jesup_v, jesup_t.astimezone(), "actual SJRWMD telemetry reading"
        raise

    _report(900, "Checking reading against Harney/Monroe")
    implied_at_reading = predict(_nearest(harney, jesup_t), _nearest(monroe, jesup_t))
    plausible = abs(jesup_v - implied_at_reading) <= JESUP_RESIDUAL_THRESHOLD_FT
    fresh = now - jesup_t <= JESUP_OFFLINE_GAP

    if plausible and fresh:
        _report(1000, "Done")
        return jesup_v, jesup_t.astimezone(), "actual SJRWMD telemetry reading"

    harney_now, monroe_now = harney[-1][1], monroe[-1][1]
    if plausible:
        # Stale but trustworthy at the time it was taken - anchor the live estimate to it.
        bias = jesup_v - implied_at_reading
        reason = f"SJRWMD gauge offline since {jesup_t.astimezone():%b %d, %I:%M %p %Z}"
    else:
        # Disagreed with Harney+Monroe by more than the plausible range - ignored outright,
        # including as a bias anchor.
        bias = 0.0
        reason = "live SJRWMD reading was outside the plausible range vs. Harney+Monroe"

    estimate = predict(harney_now, monroe_now) + bias
    _report(1000, "Done")
    return estimate, now.astimezone(), f"estimated from Harney+Monroe ({reason})"


def latest():
    """Retrieve the latest usable Lake Jesup water-level reading as a JSON object - flat
    scalar fields so iOS Shortcuts' "Get Dictionary from Input" can read each one directly by
    key, no nested "Get Value for Key" chaining needed."""
    height, when, method = latest_jesup_with_method()
    return json.dumps({
        "height_ft": round(height, 2),
        "date": when.strftime("%b %d, %Y"),
        "time": when.strftime("%I:%M %p %Z"),
        "datetime_iso": when.isoformat(),
        "method": method,
    })


def main():
    """Main program entry point."""
    try:
        print(latest())
    except Exception as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
