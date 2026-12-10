"""
Search the full 2008-2026 6-hourly record for intense, concentrated rain bursts (not just named
storms) and test whether burst intensity/concentration predicts Personal 2.0's forecast error.
Uses the already-baked coefficients (no refitting) - pure diagnostic pass over real history.
"""
import json, datetime, csv
from baked_personal2_coefficients import WEK_BETA, SURGE_BETA_H, SURGE_BETA_M, HARNEY_BETA, MONROE_BETA

STEP = datetime.timedelta(hours=6)
SURGE_LAG_STEPS = 20
TREND_LOOKBACK_STEPS = 4
TRAILING_STEPS = 56

def load_6h_series(path):
    raw = json.load(open(path))
    return {datetime.datetime.fromisoformat(k): v for k, v in raw.items()}

harney = load_6h_series('harney_6h.json')
monroe = load_6h_series('monroe_6h.json')
wekiva = load_6h_series('wekiva_6h.json')
mayport_surge = load_6h_series('mayport_surge_6h.json')
mlb = load_6h_series('mlb_6h.json')
vrb = load_6h_series('vrb_6h.json')
xmr = load_6h_series('xmr_6h.json')
sfb = load_6h_series('sfb_6h.json')

basin = {}
for dt in set(mlb) | set(vrb) | set(xmr):
    vals, wsum = [], 0.0
    for series, w in ((mlb, 0.3), (vrb, 0.5), (xmr, 0.2)):
        if dt in series:
            vals.append(series[dt] * w)
            wsum += w
    if wsum > 0:
        basin[dt] = sum(vals) / wsum
local = sfb
wekiva_rain = sfb

jesup_daily = {}
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        jesup_daily[datetime.date.fromisoformat(row['date'])] = float(row['jesup_water_level_ft'])

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

def trailing_sum(series, dt, steps=TRAILING_STEPS):
    total, any_data = 0.0, False
    for i in range(steps):
        v = series.get(dt - i * STEP)
        if v is not None: total += v; any_data = True
    return total if any_data else None

def future_sum(series, dt, k):
    total, any_data = 0.0, False
    for i in range(1, k + 1):
        v = series.get(dt + i * STEP)
        if v is not None: total += v; any_data = True
    return total if any_data else None

def wekiva_forecast(beta, dt, k):
    v, v1 = wekiva.get(dt), wekiva.get(dt - TREND_LOOKBACK_STEPS * STEP)
    rw = trailing_sum(wekiva_rain, dt)
    frw, any_data = 0.0, False
    for i in range(1, k + 1):
        fv = wekiva_rain.get(dt + i * STEP)
        if fv is not None: frw += fv; any_data = True
    if None in (v, v1, rw) or beta is None: return None
    return beta[0] + beta[1]*v + beta[2]*(v-v1) + beta[3]*rw + beta[4]*frw

def surge_forecast(beta, surge, dt, k):
    src = surge.get(dt)
    if src is None or beta is None: return None
    lagged = surge.get(dt + (k - SURGE_LAG_STEPS) * STEP) if k >= SURGE_LAG_STEPS else None
    return beta[0] + beta[1]*src + beta[2]*(lagged if lagged is not None else 0.0)

def predict_ahead(beta, series, dt, k, wek_beta, surge_beta):
    v, v1 = series.get(dt), series.get(dt - TREND_LOOKBACK_STEPS * STEP)
    if v is None or v1 is None or beta is None: return None
    rb, frb = trailing_sum(basin, dt), future_sum(basin, dt, k)
    rl, frl = trailing_sum(local, dt), future_sum(local, dt, k)
    wf = wekiva_forecast(wek_beta, dt, k)
    sf = surge_forecast(surge_beta, mayport_surge, dt, k)
    if None in (rb, frb, rl, frl, wf, sf): return None
    xs = [v, v - v1, rb, frb, rl, frl, wf, sf]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

# --- burst metrics over the FUTURE window (1..k steps ahead of the issue time) ---
def burst_metrics(series, dt, k):
    vals = [series.get(dt + i * STEP) for i in range(1, k + 1)]
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    total = sum(vals)
    max6h = max(vals)
    # max 24h (4 consecutive 6h bins) via sliding window
    max24h = 0.0
    for i in range(len(vals) - 3):
        max24h = max(max24h, sum(vals[i:i+4]))
    concentration = max24h / total if total > 0.01 else 0.0
    return {'total': total, 'max6h': max6h, 'max24h': max24h, 'concentration': concentration}

def corr(xs, ys):
    n = len(xs)
    if n < 3: return 0.0
    mx, my = sum(xs)/n, sum(ys)/n
    sxy = sum((x-mx)*(y-my) for x,y in zip(xs,ys))
    sxx = sum((x-mx)**2 for x in xs); syy = sum((y-my)**2 for y in ys)
    return sxy/(sxx*syy)**0.5 if sxx>0 and syy>0 else 0.0

K = 36  # 9 days, the project's standard reporting lead time
all_dates = sorted(set(harney) & set(monroe))
print(f'Scanning {len(all_dates)} 6-hourly issue times at K={K} steps ({K/4:.0f} days) ahead...')

results = []
for dt in all_dates:
    beta_h, beta_m = HARNEY_BETA[K], MONROE_BETA[K]
    wek_beta = WEK_BETA[K]
    h_pred = predict_ahead(beta_h, harney, dt, K, wek_beta, SURGE_BETA_H[K])
    m_pred = predict_ahead(beta_m, monroe, dt, K, wek_beta, SURGE_BETA_M[K])
    if h_pred is None or m_pred is None:
        continue
    target_dt = dt + K * STEP
    h_actual, m_actual = harney.get(target_dt), monroe.get(target_dt)
    if h_actual is None or m_actual is None:
        continue
    pred_j = jesup_translate(h_pred, m_pred)
    actual_j = jesup_translate(h_actual, m_actual)
    err = actual_j - pred_j
    bm_local = burst_metrics(local, dt, K)
    bm_basin = burst_metrics(basin, dt, K)
    if bm_local is None or bm_basin is None:
        continue
    results.append({
        'dt': dt, 'err': err, 'abs_err': abs(err),
        'local_total': bm_local['total'], 'local_max6h': bm_local['max6h'],
        'local_max24h': bm_local['max24h'], 'local_conc': bm_local['concentration'],
        'basin_total': bm_basin['total'], 'basin_max6h': bm_basin['max6h'],
        'basin_max24h': bm_basin['max24h'], 'basin_conc': bm_basin['concentration'],
    })

print(f'{len(results)} usable samples\n')

abs_errs = [r['abs_err'] for r in results]
print(f'{"metric":<20}{"corr with |err|":>18}')
for key in ['local_total','local_max6h','local_max24h','local_conc','basin_total','basin_max6h','basin_max24h','basin_conc']:
    vals = [r[key] for r in results]
    print(f'{key:<20}{corr(vals, abs_errs):>18.3f}')

json.dump([{**r, 'dt': r['dt'].isoformat()} for r in results], open('burst_scan_results.json', 'w'))
print('\nwrote burst_scan_results.json')
