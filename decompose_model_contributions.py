"""Decompose Personal 2.0's predicted CHANGE (not level) into each feature's additive
contribution, averaged across the full historical record at K=36 (9-day lead, standard
reporting horizon). Since the model is linear, predicted_delta = predicted_level - v is exactly
a sum of per-term pieces (beta_i * feature_i); this measures, on average, what share of that sum
each piece accounts for - treating Harney and Monroe's own forecasts separately, then blending
them with the same linear weights the Harney/Monroe -> Jesup translation uses, to answer "what
drives the predicted change in Jesup specifically."
"""
import datetime, statistics
import backtest_personal2 as b2
from baked_personal2_coefficients import WEK_BETA, SURGE_BETA_H, SURGE_BETA_M, HARNEY_BETA, MONROE_BETA

K = 36
STEP = b2.STEP
wek_beta = WEK_BETA[K]
surge_beta_h, surge_beta_m = SURGE_BETA_H[K], SURGE_BETA_M[K]
beta_h, beta_m = HARNEY_BETA[K], MONROE_BETA[K]

TERM_NAMES = ['level_adjustment', 'trend', 'trailing_basin_rain', 'future_basin_rain',
              'trailing_local_rain', 'future_local_rain', 'wekiva_forecast', 'surge_forecast',
              'basin_rain_burst', 'local_rain_burst']

def terms_for(series, dt, beta, wb, sbh_or_m):
    v, v1 = series.get(dt), series.get(dt - b2.TREND_LOOKBACK_STEPS * STEP)
    if v is None or v1 is None:
        return None
    rb, frb = b2.trailing_sum(b2.basin, dt), b2.future_sum(b2.basin, dt, K)
    rl, frl = b2.trailing_sum(b2.local, dt), b2.future_sum(b2.local, dt, K)
    wf = b2.wekiva_forecast(wb, dt, K)
    sf = b2.surge_forecast(sbh_or_m, dt, K) if series is b2.harney else b2.surge_forecast(sbh_or_m, dt, K)
    burst_b = b2.future_max24h(b2.basin, dt, K)
    burst_l = b2.future_max24h(b2.local, dt, K)
    if None in (rb, frb, rl, frl, wf, sf):
        return None
    xs = [v, v - v1, rb, frb, rl, frl, wf, sf, burst_b, burst_l]
    raw_terms = [beta[1 + i] * x for i, x in enumerate(xs)]
    # xs[0]=v pairs with beta[1]; fold that into "level_adjustment" as (beta[1]-1)*v so the sum
    # of all returned terms plus the untouched v equals the full predicted_delta.
    level_adj = (beta[1] - 1.0) * v
    rest = raw_terms[1:]  # trend, trailing_basin..local_burst (9 terms, matches TERM_NAMES[1:])
    return [level_adj] + rest, beta[0]  # beta[0] intercept returned separately

all_dates = sorted(set(b2.harney) & set(b2.monroe))
print(f'Decomposing {len(all_dates)} issue times at K={K} ({K/4:.0f} days)...')

JBH, JBM = 0.24632744874944187, 0.641794036004464  # Harney/Monroe -> Jesup linear weights (ignoring the small interaction term for this decomposition)

sum_abs_share = [0.0] * (len(TERM_NAMES) + 1)  # +1 for intercept, index 0
sum_signed = [0.0] * (len(TERM_NAMES) + 1)
sum_abs = [0.0] * (len(TERM_NAMES) + 1)
n = 0
for dt in all_dates:
    rh = terms_for(b2.harney, dt, beta_h, wek_beta, surge_beta_h)
    rm = terms_for(b2.monroe, dt, beta_m, wek_beta, surge_beta_m)
    if rh is None or rm is None:
        continue
    terms_h, intercept_h = rh
    terms_m, intercept_m = rm
    # blend Harney's and Monroe's own term-i contribution using the Jesup translation weights
    blended = [JBH * intercept_h + JBM * intercept_m] + [JBH * th + JBM * tm for th, tm in zip(terms_h, terms_m)]
    total_abs = sum(abs(t) for t in blended)
    if total_abs < 1e-9:
        continue
    for i, t in enumerate(blended):
        sum_abs_share[i] += abs(t) / total_abs
        sum_signed[i] += t
        sum_abs[i] += abs(t)
    n += 1

print(f'n = {n} usable samples\n')
names = ['intercept (baseline)'] + TERM_NAMES
print(f'{"term":<24}{"avg share of |total|":>22}{"mean (ft)":>12}{"mean |term|| (ft)":>19}')
rows = []
for i, name in enumerate(names):
    share = sum_abs_share[i] / n * 100
    mean_signed = sum_signed[i] / n
    mean_abs = sum_abs[i] / n
    rows.append((name, share, mean_signed, mean_abs))
    print(f'{name:<24}{share:>21.1f}%{mean_signed:>+12.3f}{mean_abs:>19.3f}')

rain_terms = {'trailing_basin_rain', 'future_basin_rain', 'trailing_local_rain', 'future_local_rain',
              'wekiva_forecast', 'basin_rain_burst', 'local_rain_burst'}
rain_share = sum(s for name, s, _, _ in rows if name in rain_terms)
other_share = sum(s for name, s, _, _ in rows if name not in rain_terms)
print(f'\nrain-related terms combined (basin/local rain, wekiva sub-model, rain bursts): {rain_share:.1f}%')
print(f'everything else (intercept, level adjustment, trend, surge): {other_share:.1f}%')
