"""Calibrate a 'storm regime' detector: how does a burst/rain score, computed ONLY from
observable-at-forecast-time rain data (trailing + real QPF-capped future, same convention as
the already-validated burst feature), distinguish the 5 known storms' own issue times from the
general population of ordinary days? At K=32 (8 days), the deployed standard."""
import datetime
import backtest_personal2 as b2

K = 32

def storm_score(dt):
    """Combines the already-validated burst feature (largest 24h rain in the real QPF-capped
    window) with the future rain TOTAL, basin+local - both already proven informative
    (r=0.44, r=0.41 respectively against forecast |error| in search_rain_bursts.py)."""
    k_qpf = min(K, b2.QPF_HORIZON_STEPS)
    burst = max(b2.future_max24h(b2.basin, dt, k_qpf), b2.future_max24h(b2.local, dt, k_qpf))
    total = max(b2.future_sum(b2.basin, dt, k_qpf) or 0, b2.future_sum(b2.local, dt, k_qpf) or 0)
    return burst, total

print('Storm score at each named storm\'s own K=32-steps-before-peak issue time:')
print(f'{"storm":<10}{"burst (in)":>12}{"future total (in)":>20}')
storm_scores = []
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * b2.STEP
    burst, total = storm_score(issue_dt)
    storm_scores.append((label, burst, total))
    print(f'{label:<10}{burst:>12.2f}{total:>20.2f}')

print('\nDistribution across all ~27,000 ordinary issue times:')
all_dates = sorted(b2.harney)
bursts, totals = [], []
for dt in all_dates:
    burst, total = storm_score(dt)
    bursts.append(burst); totals.append(total)
bursts.sort(); totals.sort()
n = len(bursts)
for pct in [50, 75, 90, 95, 97, 99, 99.5, 100]:
    idx = min(n - 1, int(n * pct / 100))
    print(f'  p{pct:<6}burst={bursts[idx]:.2f} in   future_total={totals[idx]:.2f} in')

min_storm_burst = min(s[1] for s in storm_scores)
min_storm_total = min(s[2] for s in storm_scores)
pct_below_burst = sum(1 for b in bursts if b < min_storm_burst) / n * 100
pct_below_total = sum(1 for t in totals if t < min_storm_total) / n * 100
print(f'\nweakest storm burst = {min_storm_burst:.2f} in -> {pct_below_burst:.1f}% of ordinary days are below it')
print(f'weakest storm future_total = {min_storm_total:.2f} in -> {pct_below_total:.1f}% of ordinary days are below it')
