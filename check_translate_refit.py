"""Does refitting jesup_translate (currently baked coefficients, fit at some point in the past)
on the FULL available data (1996-2026, now including Ian/Milton/the current event) change anything
meaningful - and does it reduce check_translate_same_day_bias.py's documented +1.06in persistent
same-day bias? jesup_harney_merged.csv has no Monroe column (data_store.monroe_daily()'s own
docstring) - use data_store's Monroe series, converted back to NATIVE datum to match this file's
Harney convention (bt.jesup_translate/JB0 etc. are native-datum coefficients).
"""
import csv, datetime
import backtest_personal2 as bt
import data_store as ds

jesup_h = {}
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        d = datetime.date.fromisoformat(row['date'])
        try:
            jesup_h[d] = (float(row['jesup_water_level_ft']), float(row['harney_gage_height_ft']))
        except (KeyError, ValueError):
            continue
print(f'{len(jesup_h)} rows with harney+jesup, {min(jesup_h)} to {max(jesup_h)}')

monroe_native_daily = {d: v + ds.MONROE_NAVD88_OFFSET for d, v in ds.monroe_daily().items()}
print(f'{len(monroe_native_daily)} rows with monroe')

X, Y = [], []
for d, (j, h) in jesup_h.items():
    m = monroe_native_daily.get(d)
    if m is None: continue
    X.append([h, m, h*m])
    Y.append(j)
print(f'{len(X)} complete rows for refit')

beta = bt.fit_ols(X, Y, [1.0]*len(X))
print(f'\nREFIT (full data, native datum): B0={beta[0]:.6f} BH={beta[1]:.6f} BM={beta[2]:.6f} BI={beta[3]:.6f}')
print(f'CURRENT BAKED (backtest_personal2.jesup_translate): JB0={bt.JB0} JBH={bt.JBH} JBM={bt.JBM} JBI={bt.JBI}')

# Compare predictions + same-day bias on the full dataset, both formulas
old_errs, new_errs = [], []
for d, (j, h) in jesup_h.items():
    m = monroe_native_daily.get(d)
    if m is None: continue
    old_pred = bt.jesup_translate(h, m)
    new_pred = beta[0] + beta[1]*h + beta[2]*m + beta[3]*h*m
    old_errs.append(j - old_pred)
    new_errs.append(j - new_pred)

mean_old = sum(old_errs)/len(old_errs)
mean_new = sum(new_errs)/len(new_errs)
rmse_old = (sum(e*e for e in old_errs)/len(old_errs))**0.5
rmse_new = (sum(e*e for e in new_errs)/len(new_errs))**0.5
print(f'\nCURRENT formula: mean_bias={mean_old*12:+.2f}in  RMSE={rmse_old:.4f}ft')
print(f'REFIT formula:   mean_bias={mean_new*12:+.2f}in  RMSE={rmse_new:.4f}ft')
