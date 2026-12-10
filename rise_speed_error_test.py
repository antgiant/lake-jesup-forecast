"""How big is the equation's typical error on days with a similar rise speed to right now?
Reuses jesup_equation_error_histogram.py's exact data (predict(harney,monroe) - actual_jesup,
same-day actual inputs, no live bias correction) across the full 1996-2026 record, but bins by
the day's ACTUAL rate of change (today's level - yesterday's level) instead of by date, to see
whether a faster rise/fall correlates with a bigger equation error - the anecdote from Ian's
fastest-rising day (-0.75 ft) suggested yes; this checks it against all 30 years, not one storm.
"""
import csv, datetime
from predict_jesup_crest import predict, HARNEY_NAVD88_OFFSET, MONROE_NAVD88_OFFSET

def load_dv_simple(path, col_idx=3):
    out = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or not line.strip(): continue
            parts = line.rstrip('\n').split('\t')
            if parts[0] == 'agency_cd' or parts[1] == '15s': continue
            date, val = parts[2], parts[col_idx]
            if val == '': continue
            try: out[datetime.date.fromisoformat(date)] = float(val)
            except ValueError: pass
    return out

jesup, harney = {}, {}
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        d = datetime.date.fromisoformat(row['date'])
        if row['jesup_water_level_ft']:
            jesup[d] = float(row['jesup_water_level_ft'])
        if row['harney_gage_height_ft']:
            harney[d] = float(row['harney_gage_height_ft'])
monroe = load_dv_simple('monroe_dv.rdb')

dates = sorted(d for d in jesup if d in harney and d in monroe)
rows = []
for d in dates:
    d_prev = d - datetime.timedelta(days=1)
    if d_prev not in jesup:
        continue
    trend = jesup[d] - jesup[d_prev]
    h = harney[d] - HARNEY_NAVD88_OFFSET
    m = monroe[d] - MONROE_NAVD88_OFFSET
    err_in = (predict(h, m) - jesup[d]) * 12
    rows.append((trend, err_in))

CURRENT_RATE_FT_PER_DAY = 0.35  # observed from live hourly SJRWMD data, ~last 24h

def bucket_stats(lo, hi, label):
    subset = [e for t, e in rows if lo <= t < hi]
    if not subset:
        print(f'{label:24s} n=0')
        return
    n = len(subset)
    mean_e = sum(subset) / n
    rmse = (sum(e * e for e in subset) / n) ** 0.5
    print(f'{label:24s} n={n:5d}   mean={mean_e:+.2f} in   RMSE={rmse:.2f} in   '
          f'range=[{min(subset):+.2f}, {max(subset):+.2f}] in')

print(f'All {len(rows)} days (reference, same as the 30-year histogram):')
bucket_stats(-999, 999, '  all days')
print()
print('Binned by actual day-to-day Jesup rate of change (ft/day):')
bucket_stats(-999, -0.10, '  receding fast (<-0.10)')
bucket_stats(-0.10, -0.02, '  receding slow')
bucket_stats(-0.02, 0.02, '  ~flat')
bucket_stats(0.02, 0.10, '  rising slow')
bucket_stats(0.10, 0.25, '  rising moderate')
bucket_stats(0.25, 0.45, '  rising fast (today is ~0.35)')
bucket_stats(0.45, 999, '  rising very fast')
