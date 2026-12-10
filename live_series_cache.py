"""Small on-disk cache for live-fetched time series (Harney/Monroe/Jesup level, trailing rainfall),
so the 30-minute scheduled poll never re-asks a live API for a timestamp range it already has on
disk. This does NOT resample or discard resolution to save time - every point either source ever
returns is kept at its own native timestamp; it only closes the gap since the last cached point,
re-fetching a small overlap window (not the whole retention window) to guard against any gap/dedup
edge case. Used by build_trend_charts.py and build_jeffrey_predictor.py.
"""
import json, datetime

def _parse_iso(s):
    return datetime.datetime.fromisoformat(s)

def load_or_fetch(cache_path, fetch_fn, retention_days=35, overlap=datetime.timedelta(hours=2)):
    """fetch_fn(start_dt) -> list of (datetime, value) tuples, oldest first - the same shape every
    live fetch function in this project already returns (predict_jesup_crest.fetch_jesup_series,
    build_correction_charts.fetch_actual_series). Returns the merged (cached + freshly fetched)
    series, oldest first, deduped by exact timestamp, pruned to the last `retention_days`."""
    now = datetime.datetime.now(datetime.timezone.utc)
    retention_start = now - datetime.timedelta(days=retention_days)
    try:
        with open(cache_path) as f:
            cached = [(_parse_iso(t), v) for t, v in json.load(f)]
    except (FileNotFoundError, json.JSONDecodeError):
        cached = []

    fetch_start = max(retention_start, cached[-1][0] - overlap) if cached else retention_start
    fresh = fetch_fn(fetch_start)

    merged = {}
    for t, v in cached:
        if t >= retention_start:
            merged[t.isoformat()] = v
    for t, v in fresh:
        merged[t.isoformat()] = v
    out = sorted((_parse_iso(k), v) for k, v in merged.items())

    with open(cache_path, 'w') as f:
        json.dump([[t.isoformat(), v] for t, v in out], f)
    return out
