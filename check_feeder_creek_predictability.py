"""Quick empirical look at whether Lake Jesup's three named tributary creeks (Econlockhatchee
River, Howell Creek, Soldier Creek - confirmed via USGS site inventory as the three named streams
with gauges draining directly into the Jesup basin, per SJRWMD's own watershed naming) would be
easy or hard to predict, same spirit as this project's other check_*.py investigation scripts -
measure, don't guess.

Gauges used (the one closest to Jesup on each creek, by USGS site inventory):
  Econlockhatchee River near Chuluota   02233500  (1935-2026, by far the longest record)
  Howell Creek at Hwy 434 near Oviedo   02234344  (1999-2026)
  Soldier Creek near Longwood           02234384  (1972-2026)
Compared against Lake Jesup's own level (jesup_harney_merged.csv, already in this project).
"""
import datetime, math
import predict_jesup_crest as p1

START = '2015-01-01'

def fetch_dv(site, parm):
    """Thin shim: the rest of this script keys everything by ISO date STRING (to match jesup's
    string keys, read straight from CSV text below), but the shared fetch_usgs_dv_series() now
    returns `date`-object keys - convert back right at the call site so no downstream logic has
    to change."""
    return {d.isoformat(): v for d, v in p1.fetch_usgs_dv_series(site, parm, START).items()}

print('Fetching creek daily discharge + gage height (2015-2026)...')
econ_q = fetch_dv('02233500', '00060'); econ_h = fetch_dv('02233500', '00065')
howell_q = fetch_dv('02234344', '00060'); howell_h = fetch_dv('02234344', '00065')
soldier_q = fetch_dv('02234384', '00060'); soldier_h = fetch_dv('02234384', '00065')
print(f'  Econ: {len(econ_h)} days, Howell: {len(howell_h)} days, Soldier: {len(soldier_h)} days')

jesup = {}
with open('jesup_harney_merged.csv') as f:
    next(f)
    for line in f:
        parts = line.strip().split(',')
        if len(parts) >= 2 and parts[1]:
            jesup[parts[0]] = float(parts[1])

def flashiness(h):
    """Richards-Baker-style flashiness: sum|day-to-day change| / sum(level above min), on gage
    height. Higher = more erratic/spiky; lower = smoother/slower (like a lake)."""
    dates = sorted(h)
    vals = [h[d] for d in dates]
    base = min(vals)
    shifted = [v - base + 0.01 for v in vals]  # avoid div-by-zero on a flat/near-zero creek
    changes = sum(abs(shifted[i] - shifted[i-1]) for i in range(1, len(shifted)))
    total = sum(shifted)
    return changes / total if total else float('nan')

def daily_change_stats(h):
    dates = sorted(h)
    diffs = [h[dates[i]] - h[dates[i-1]] for i in range(1, len(dates))
             if (datetime.date.fromisoformat(dates[i]) - datetime.date.fromisoformat(dates[i-1])).days == 1]
    diffs.sort()
    n = len(diffs)
    p1, p99 = diffs[int(n*0.01)], diffs[int(n*0.99)]
    biggest_1day_rise = max(diffs)
    return p1, p99, biggest_1day_rise

print('\n--- Flashiness (higher = spikier/harder; Jesup itself is a large lake, very low) ---')
for name, h in [('Econlockhatchee', econ_h), ('Howell Creek', howell_h), ('Soldier Creek', soldier_h)]:
    f = flashiness(h)
    p1, p99, big = daily_change_stats(h)
    print(f'{name:16s} flashiness={f:6.3f}  typical day-to-day swing (1st-99th pct) = {p1:+.2f} to {p99:+.2f} ft, biggest 1-day rise seen = {big:.2f} ft')
jflash = flashiness(jesup)
print(f'{"Lake Jesup itself":16s} flashiness={jflash:6.3f}  (reference - this project has already established a multi-day smooth response)')

print('\n--- Backwater check: does each creek gauge track Lake Jesup level even with no rain signal? ---')
print('(correlation of creek daily gage height vs Jesup daily level, same calendar day, common dates)')
for name, h in [('Econlockhatchee', econ_h), ('Howell Creek', howell_h), ('Soldier Creek', soldier_h)]:
    common = sorted(set(h) & set(jesup))
    xs = [h[d] for d in common]
    ys = [jesup[d] for d in common]
    n = len(xs)
    mx, my = sum(xs)/n, sum(ys)/n
    cov = sum((x-mx)*(y-my) for x,y in zip(xs,ys))/n
    sx = math.sqrt(sum((x-mx)**2 for x in xs)/n)
    sy = math.sqrt(sum((y-my)**2 for y in ys)/n)
    r = cov/(sx*sy) if sx and sy else float('nan')
    print(f'{name:16s} n={n:5d} common days   r={r:+.3f}  (r close to 1 => likely backwater-controlled by the lake, not independent)')

print('\n--- Lead/lag: which day of creek level best explains Jesup level change 1-3 days later? ---')
jesup_dates_sorted = sorted(jesup)
for name, h in [('Econlockhatchee', econ_h), ('Howell Creek', howell_h), ('Soldier Creek', soldier_h)]:
    best_r, best_lag = -2, None
    for lag in range(0, 6):
        xs, ys = [], []
        for d in jesup_dates_sorted:
            dt = datetime.date.fromisoformat(d)
            src_d = (dt - datetime.timedelta(days=lag)).isoformat()
            if src_d in h and d in jesup:
                xs.append(h[src_d]); ys.append(jesup[d])
        if len(xs) < 100:
            continue
        n = len(xs)
        mx, my = sum(xs)/n, sum(ys)/n
        cov = sum((x-mx)*(y-my) for x,y in zip(xs,ys))/n
        sx = math.sqrt(sum((x-mx)**2 for x in xs)/n)
        sy = math.sqrt(sum((y-my)**2 for y in ys)/n)
        r = cov/(sx*sy) if sx and sy else float('nan')
        if r > best_r:
            best_r, best_lag = r, lag
    print(f'{name:16s} best same/lagged-day correlation with Jesup level: r={best_r:+.3f} at lag={best_lag} day(s)')
