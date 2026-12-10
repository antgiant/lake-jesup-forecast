"""Follow-up to wekiva_little_wekiva_test.py: the leading-indicator hypothesis is specifically
about RAPID-RISE nowcasting, which is a short-horizon question. The K=9 test showed no benefit -
check K=1/2/3 directly on Stage-1 (Wekiva discharge forecast) standalone RMSE, where any real
lead-time advantage should show up most clearly, before concluding the hypothesis is dead.
"""
import datetime, json
from wekiva_little_wekiva_test import (wekiva, little_wekiva, wek_rain, all_rain_dates,
                                        trailing_sum, future_sum, fit_ols)

def fit_wekiva_ahead(k, exclude_year, use_little):
    X, Y = [], []
    for d in all_rain_dates:
        if d.year == exclude_year: continue
        v, v1 = wekiva.get(d), wekiva.get(d - datetime.timedelta(days=1))
        target = wekiva.get(d + datetime.timedelta(days=k))
        rw = trailing_sum(wek_rain, d)
        frw = future_sum(wek_rain, d, k)
        row = [v, v - v1, rw, frw]
        if use_little:
            lw, lw1 = little_wekiva.get(d), little_wekiva.get(d - datetime.timedelta(days=1))
            if lw is None or lw1 is None: continue
            row += [lw, lw - lw1]
        if None in (v, v1, target, rw, frw):
            continue
        X.append(row); Y.append(target)
    return fit_ols(X, Y), len(X)

def predict_wekiva_ahead(beta, d, k, use_little):
    v, v1 = wekiva.get(d), wekiva.get(d - datetime.timedelta(days=1))
    rw = trailing_sum(wek_rain, d)
    frw = future_sum(wek_rain, d, k)
    row = [v, v - v1, rw, frw]
    if use_little:
        lw, lw1 = little_wekiva.get(d), little_wekiva.get(d - datetime.timedelta(days=1))
        if lw is None or lw1 is None: return None
        row += [lw, lw - lw1]
    if None in (v, v1, rw, frw):
        return None
    return beta[0] + sum(b * x for b, x in zip(beta[1:], row))

for k in (1, 2, 3, 5, 9):
    print(f'--- k={k} ---')
    for use_little in (False, True):
        beta, n = fit_wekiva_ahead(k, 2022, use_little)
        errs = []
        for d in all_rain_dates:
            if d.year != 2022: continue
            actual = wekiva.get(d + datetime.timedelta(days=k))
            if actual is None: continue
            p = predict_wekiva_ahead(beta, d, k, use_little)
            if p is None: continue
            errs.append(actual - p)
        rmse = (sum(e*e for e in errs)/len(errs))**0.5 if errs else float('nan')
        tag = 'WITH Little Wekiva' if use_little else 'baseline          '
        print(f'  {tag}: RMSE={rmse:7.1f} cfs  n={len(errs)}  trained n={n}')
