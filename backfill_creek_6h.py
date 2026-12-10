"""Full historical backfill for the 4 feeder-creek discharge gauges, through data_store.py's
creek_discharge_6h() - calls it repeatedly (one year fetched and persisted per call, see that
function's comment) until each creek's cache reaches 'now'. Safe to interrupt and rerun at any
point: every call persists to cache/series/{name}_discharge_6h.json before this loop asks for
the next chunk, so nothing already fetched is ever lost or re-requested.
"""
import datetime
import data_store as ds

START = {
    'gee': datetime.datetime(1986, 10, 1),
    'soldier': datetime.datetime(1986, 10, 1),
    'howell': datetime.datetime(1999, 6, 22),
    'econ': datetime.datetime(1996, 10, 1),
}

for name, start in START.items():
    while True:
        data = ds.creek_discharge_6h(name, start)
        newest = max(data) if data else start
        print(f'{name}: {len(data)} bins, newest={newest}', flush=True)
        if datetime.datetime.now() - newest < datetime.timedelta(days=2):
            break
    print(f'{name}: DONE\n')
