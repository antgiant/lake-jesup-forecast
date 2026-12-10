"""How often does the 'any signal exceeds its p95' storm-regime rule fire on ordinary days?
Confirms the detector is selective (catches storms, doesn't just relabel a third of all days)."""
import backtest_personal2 as b2

THRESH = {'trend_h': 0.17, 'trend_m': 0.12, 'trail_basin': 5.74, 'trail_local': 5.56, 'surge': 1.11}

def is_storm(dt):
    v_h, v1_h = b2.harney.get(dt), b2.harney.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
    v_m, v1_m = b2.monroe.get(dt), b2.monroe.get(dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
    trend_h = (v_h - v1_h) if None not in (v_h, v1_h) else None
    trend_m = (v_m - v1_m) if None not in (v_m, v1_m) else None
    trail_b = b2.trailing_sum(b2.basin, dt)
    trail_l = b2.trailing_sum(b2.local, dt)
    surge = b2.mayport_surge.get(dt)
    checks = [trend_h is not None and trend_h >= THRESH['trend_h'],
              trend_m is not None and trend_m >= THRESH['trend_m'],
              trail_b is not None and trail_b >= THRESH['trail_basin'],
              trail_l is not None and trail_l >= THRESH['trail_local'],
              surge is not None and surge >= THRESH['surge']]
    return any(checks)

all_dates = sorted(b2.harney)
flagged = sum(1 for dt in all_dates if is_storm(dt))
print(f'{flagged} / {len(all_dates)} issue times flagged as storm regime ({flagged/len(all_dates)*100:.1f}%)')

print('\nby year:')
from collections import defaultdict
by_year_total = defaultdict(int)
by_year_flagged = defaultdict(int)
for dt in all_dates:
    by_year_total[dt.year] += 1
    if is_storm(dt):
        by_year_flagged[dt.year] += 1
for year in sorted(by_year_total):
    t, f = by_year_total[year], by_year_flagged[year]
    print(f'  {year}: {f}/{t} ({f/t*100:.1f}%)')
