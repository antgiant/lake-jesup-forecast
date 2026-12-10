"""Directly cross-reference the two different analyses that used two different counts:
- the 213 "independent episodes" (170 + 35 + 8) found by date-clustering the big actual-delta
  buckets (0.5-1ft / 1-2ft / 2ft+) in the full ~25,300-sample scan
- the 337 "forecasts" from the 5 named storms' own +/-10 day (+/-4 for Nicole) windows

Both are indexed by issue date, so this checks, for each of the 213 episodes, whether its date
range falls inside / overlaps / is entirely outside all 5 storms' windows - and separately, of
the 337 storm-window forecasts, how many actually land in a big-delta (>0.5ft) bucket at all.
"""
import json, datetime
import backtest_personal2 as b2

d = json.load(open('height_delta_grading.json'))
results = d['results']

def episodes_for(lo, hi):
    rows = sorted([r for r in results if lo <= abs(r['actual_delta']) < hi], key=lambda r: r['date'])
    eps, cur, prev_dt = [], [], None
    for r in rows:
        dt = datetime.datetime.fromisoformat(r['date'])
        if prev_dt is not None and (dt - prev_dt) > datetime.timedelta(days=3):
            eps.append(cur); cur = []
        cur.append(r); prev_dt = dt
    if cur: eps.append(cur)
    return eps

storm_windows = []
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    storm_windows.append((label, peak_date - datetime.timedelta(days=win), peak_date + datetime.timedelta(days=win)))

print('5 storm windows (issue-date ranges used by the 337-forecast test):')
for label, lo, hi in storm_windows:
    print(f'  {label:<10}{lo} to {hi}')

all_eps = []
for lo, hi in [(0.5,1.0),(1.0,2.0),(2.0,100)]:
    all_eps.extend(episodes_for(lo, hi))

print(f'\n{len(all_eps)} total episodes across the 3 big-delta buckets.')
overlap_count, no_overlap_count = 0, 0
overlap_detail = []
for e in all_eps:
    start = datetime.datetime.fromisoformat(e[0]['date']).date()
    end = datetime.datetime.fromisoformat(e[-1]['date']).date()
    hit = None
    for label, lo, hi in storm_windows:
        if start <= hi and end >= lo:
            hit = label; break
    if hit:
        overlap_count += 1
        overlap_detail.append((hit, start, end, len(e)))
    else:
        no_overlap_count += 1

print(f'episodes overlapping a named storm window: {overlap_count}')
print(f'episodes with NO overlap with any named storm window: {no_overlap_count}')
print('\noverlapping episodes detail:')
for label, start, end, n in overlap_detail:
    print(f'  {label:<10}{start} to {end}  n={n}')

# Other direction: of the 337 storm-window forecasts, how many actually fall in a big (>=0.5ft) bucket?
print('\n--- of the 337 storm-window issue times, how many have actual |delta| >= 0.5 ft? ---')
by_date = {r['date'][:10]: r for r in results}
K = b2.K
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    window_dates = [dt for dt in b2.all_dates if abs((dt.date() - peak_date).days) <= win]
    big = 0
    matched = 0
    for dt in window_dates:
        r = by_date.get(dt.date().isoformat())
        # NOTE: by_date keyed on issue date's calendar day only (approximate - multiple 6h
        # issue times share a calendar day, so this under-counts matches; good enough to
        # characterize the window's typical delta magnitude)
        if r is not None:
            matched += 1
            if abs(r['actual_delta']) >= 0.5:
                big += 1
    print(f'  {label:<10}{len(window_dates)} issue times in window, {matched} found in the delta-scan results, {big} with |actual_delta|>=0.5ft')
