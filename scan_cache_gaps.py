"""Scan every live cache/series/*.json file for INTERNAL gaps (missing expected bins in the
MIDDLE of the series, not just naturally being behind "now") - the same kind of hole found in
the wekiva 6h cache (fetch-only-the-newest-gap logic can never backfill a hole once created,
whatever caused it)."""
import json, datetime, glob

def parse_key(k):
    try:
        return datetime.datetime.fromisoformat(k)
    except ValueError:
        return datetime.date.fromisoformat(k)

for path in sorted(glob.glob('cache/series/*.json')):
    try:
        raw = json.load(open(path))
    except Exception as e:
        print(f'{path}: failed to load ({e})')
        continue
    if not isinstance(raw, dict) or not raw:
        continue
    try:
        keys = sorted(parse_key(k) for k in raw.keys())
    except Exception:
        continue
    if len(keys) < 3:
        continue
    is_datetime = isinstance(keys[0], datetime.datetime)
    step = (keys[1] - keys[0])
    # Infer the typical step from the median gap between consecutive keys (robust to a few holes)
    gaps = sorted((b - a) for a, b in zip(keys, keys[1:]))
    typical = gaps[len(gaps) // 2]
    if typical.total_seconds() <= 0:
        continue
    threshold = typical * 4  # flag anything >= 4x the typical step as a real gap
    holes = [(a, b) for a, b in zip(keys, keys[1:]) if (b - a) > threshold]
    if holes:
        print(f'{path}: typical_step={typical}, {len(holes)} gap(s) found:')
        for a, b in holes[:10]:
            print(f'    {a}  ->  {b}   (missing {b-a})')
