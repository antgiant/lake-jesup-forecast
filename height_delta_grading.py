"""
"Delta grading" analysis requested by the user: for every historical 6-hourly issue time (not
just storms), compute the REAL height change (actual_delta = actual Jesup level at target time -
actual Jesup level at issue time) and the PREDICTED height change (predicted_delta = predicted
Jesup level at target time - actual Jesup level at issue time, same baseline), then grade the
forecast as:

    pct_error = (predicted_delta - actual_delta) / actual_delta * 100

This is the signed-difference-over-actual convention (matches the user's "2 ft real, 1.75 ft
predicted -> 12.5%" example exactly: (1.75-2)/2*100 = -12.5%). Their other example ("1 inch real,
2 inch predicted -> 200%") reads as a straight ratio (predicted/actual*100) instead, which is a
different, incompatible formula for the same scenario (100% vs 200%) - the two can't both be
satisfied by one formula. Using the signed-difference convention since it's the standard
"percent error" definition and matches the second example exactly.

Height = Jesup's own level (jesup_translate(harney, monroe)), not Harney/Monroe directly, since
Jesup is the actual deliverable this whole project predicts. Evaluated at K=36 steps (9 days),
this project's standard reporting lead time, using the already-baked Personal 2.0 coefficients.
"""
import json, datetime, csv
from baked_personal2_coefficients import WEK_BETA, SURGE_BETA_H, SURGE_BETA_M, HARNEY_BETA, MONROE_BETA

STEP = datetime.timedelta(hours=6)
SURGE_LAG_STEPS = 20
TREND_LOOKBACK_STEPS = 4
TRAILING_STEPS = 56
K = 36  # 9 days, this project's standard reporting lead time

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

def future_max24h(series, dt, k):
    vals = [series.get(dt + i * STEP) for i in range(1, k + 1)]
    vals = [v for v in vals if v is not None]
    if len(vals) < 4: return 0.0
    best = 0.0
    for i in range(len(vals) - 3):
        best = max(best, sum(vals[i:i+4]))
    return best

def wekiva_forecast(beta, dt, k):
    v, v1 = wekiva.get(dt), wekiva.get(dt - TREND_LOOKBACK_STEPS * STEP)
    rw, frw = trailing_sum(wekiva_rain, dt), future_sum(wekiva_rain, dt, k)
    if None in (v, v1, rw, frw) or beta is None: return None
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
    burst_b, burst_l = future_max24h(basin, dt, k), future_max24h(local, dt, k)
    if None in (rb, frb, rl, frl, wf, sf): return None
    xs = [v, v - v1, rb, frb, rl, frl, wf, sf, burst_b, burst_l]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

all_dates = sorted(set(harney) & set(monroe))
print(f'Scanning {len(all_dates)} issue times at K={K} ({K/4:.0f} days)...')

beta_h, beta_m = HARNEY_BETA[K], MONROE_BETA[K]
wek_beta = WEK_BETA[K]
surge_beta_h, surge_beta_m = SURGE_BETA_H[K], SURGE_BETA_M[K]

results = []
skipped_zero = 0
for dt in all_dates:
    h_now, m_now = harney.get(dt), monroe.get(dt)
    target_dt = dt + K * STEP
    h_actual, m_actual = harney.get(target_dt), monroe.get(target_dt)
    if None in (h_now, m_now, h_actual, m_actual):
        continue
    h_pred = predict_ahead(beta_h, harney, dt, K, wek_beta, surge_beta_h)
    m_pred = predict_ahead(beta_m, monroe, dt, K, wek_beta, surge_beta_m)
    if h_pred is None or m_pred is None:
        continue

    issue_j = jesup_translate(h_now, m_now)
    actual_j = jesup_translate(h_actual, m_actual)
    pred_j = jesup_translate(h_pred, m_pred)

    actual_delta = actual_j - issue_j
    predicted_delta = pred_j - issue_j

    if abs(actual_delta) < 0.03:  # avoid divide-by-near-zero blowups; flagged separately below
        skipped_zero += 1
        continue

    pct_error = (predicted_delta - actual_delta) / actual_delta * 100
    results.append({
        'date': dt.isoformat(), 'actual_delta': round(actual_delta, 4),
        'predicted_delta': round(predicted_delta, 4), 'pct_error': round(pct_error, 2),
    })

print(f'{len(results)} usable samples ({skipped_zero} excluded for |actual_delta| < 0.03 ft)')

pct_errors = [r['pct_error'] for r in results]
pct_errors_sorted = sorted(pct_errors)
n = len(pct_errors_sorted)
median = pct_errors_sorted[n // 2]
p25 = pct_errors_sorted[n // 4]
p75 = pct_errors_sorted[3 * n // 4]
within25 = sum(1 for p in pct_errors if abs(p) <= 25) / n * 100
within50 = sum(1 for p in pct_errors if abs(p) <= 50) / n * 100

print(f'\nmedian pct_error = {median:+.1f}%   IQR = [{p25:+.1f}%, {p75:+.1f}%]')
print(f'{within25:.1f}% of forecasts within +/-25% of the real delta')
print(f'{within50:.1f}% of forecasts within +/-50% of the real delta')

# binned summary by |actual_delta| magnitude
bins = [(0.03, 0.1), (0.1, 0.25), (0.25, 0.5), (0.5, 1.0), (1.0, 2.0), (2.0, 100)]
print(f'\n{"|actual delta| bin (ft)":<26}{"n":>7}{"median %":>10}{"p25":>8}{"p75":>8}')
binned_summary = []
for lo, hi in bins:
    sub = [r['pct_error'] for r in results if lo <= abs(r['actual_delta']) < hi]
    if not sub:
        continue
    sub_sorted = sorted(sub)
    m = len(sub_sorted)
    med = sub_sorted[m // 2]
    q1 = sub_sorted[m // 4]
    q3 = sub_sorted[3 * m // 4]
    label = f'{lo:.2f}-{hi:.2f}' if hi < 100 else f'{lo:.2f}+'
    print(f'{label:<26}{m:>7}{med:>10.1f}{q1:>8.1f}{q3:>8.1f}')
    binned_summary.append({'bin': label, 'lo': lo, 'hi': hi, 'n': m, 'median': med, 'p25': q1, 'p75': q3})

json.dump({'results': results, 'binned_summary': binned_summary,
           'overall': {'median': median, 'p25': p25, 'p75': p75, 'within25': within25, 'within50': within50, 'n': n}},
          open('height_delta_grading.json', 'w'))
print('\nwrote height_delta_grading.json')
