"""Broaden the storm-score candidates beyond future rain (which completely missed Ian - the
rain had already fallen upstream and was propagating down, not still ahead of the forecast
window). Check trailing rain, current trend magnitude, and current surge reading - signals that
reflect water already in the pipeline, not just what's forecast to fall next."""
import datetime
import backtest_personal2 as b2

K = 32

def scores(dt):
    v_h, v1_h = b2.harney.get(dt), b2.harney.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
    v_m, v1_m = b2.monroe.get(dt), b2.monroe.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
    trend_h = (v_h - v1_h) if None not in (v_h, v1_h) else None
    trend_m = (v_m - v1_m) if None not in (v_m, v1_m) else None
    trail_b = b2.trailing_sum(b2.basin, dt)
    trail_l = b2.trailing_sum(b2.local, dt)
    surge = b2.mayport_surge.get(dt)
    return trend_h, trend_m, trail_b, trail_l, surge

print('Signal values at each named storm\'s own K=32-steps-before-peak issue time:')
print(f'{"storm":<10}{"trend_h":>9}{"trend_m":>9}{"trail_basin":>13}{"trail_local":>13}{"surge":>8}')
storm_vals = []
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * b2.STEP
    vals = scores(issue_dt)
    storm_vals.append((label, vals))
    th, tm, tb, tl, sg = vals
    print(f'{label:<10}{th if th is not None else float("nan"):>9.3f}{tm if tm is not None else float("nan"):>9.3f}'
          f'{tb if tb is not None else float("nan"):>13.2f}{tl if tl is not None else float("nan"):>13.2f}'
          f'{sg if sg is not None else float("nan"):>8.3f}')

print('\nDistribution across all ordinary issue times:')
all_dates = sorted(b2.harney)
all_scores = [scores(dt) for dt in all_dates]
names = ['trend_h', 'trend_m', 'trail_basin', 'trail_local', 'surge']
for i, name in enumerate(names):
    vals = sorted(v[i] for v in all_scores if v[i] is not None)
    n = len(vals)
    pcts = {}
    for p in [50, 75, 90, 95, 99]:
        idx = min(n-1, int(n*p/100))
        pcts[p] = vals[idx]
    print(f'{name:<13}' + '  '.join(f'p{p}={pcts[p]:.2f}' for p in [50,75,90,95,99]))
