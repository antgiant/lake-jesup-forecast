"""
Is the project's NORMAL_RMSE (0.155 ft) - a GLOBAL, unconditional historical RMSE of
predict(harney,monroe) vs actual jesup, mixed across all 28 years/conditions without any
per-point bias correction - the right thing to add (as a constant, lead-time-independent floor)
on top of a forecast that starts from a LIVE BIAS CORRECTION anchored to TODAY's exact observed
Jesup level? Hypothesis: once you bias-correct at a reference day D, the translation formula's
residual error on NEARBY days (D+1, D+2, ...) should be much SMALLER than the global 0.155,
growing toward something like the global figure only at longer lags - because the bias absorbs
whatever systematic offset applies right now, and only the model's LOCAL curvature error remains
for small (h,m) drift. If true, using a flat 0.155 floor overstates near-term uncertainty and
is exactly why the published chart's NWS band looked "static" for the first ~2 days (HEFS's own
genuinely tiny near-term uncertainty was being swamped by this oversized constant).
"""
import csv, datetime
import predict_jesup_crest as p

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
        jesup[d] = float(row['jesup_water_level_ft'])
        if row['harney_gage_height_ft']:
            harney[d] = float(row['harney_gage_height_ft'])
monroe = load_dv_simple('monroe_dv.rdb')

dates = sorted(d for d in jesup if d in harney and d in monroe)
print(f'{len(dates)} usable days')

MAX_LAG = 14
residuals_by_lag = {L: [] for L in range(MAX_LAG + 1)}
date_set = set(dates)
for d in dates:
    bias_d = jesup[d] - p.predict(harney[d], monroe[d])
    for L in range(MAX_LAG + 1):
        d2 = d + datetime.timedelta(days=L)
        if d2 not in date_set:
            continue
        predicted = p.predict(harney[d2], monroe[d2]) + bias_d
        residuals_by_lag[L].append(predicted - jesup[d2])

print(f'{"lag(days)":>10} {"n":>8} {"rmse":>8}')
curve = {}
for L in range(MAX_LAG + 1):
    res = residuals_by_lag[L]
    rmse = (sum(r * r for r in res) / len(res)) ** 0.5
    curve[L] = rmse
    print(f'{L:>10} {len(res):>8} {rmse:>8.4f}')

import json
json.dump(curve, open('translation_rmse_by_lag.json', 'w'), indent=1)
print('\nwrote translation_rmse_by_lag.json')
