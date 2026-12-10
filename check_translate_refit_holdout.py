"""Validate check_translate_refit_v2.py's finding properly: refit jesup_translate on
TRAIN_2022_EXCLUDED only (the project's standard holdout), test bias/RMSE on 2022 alone - make
sure the dramatic in-sample improvement isn't just overfitting to the full dataset.
"""
import backtest_personal2 as bt

X_train, Y_train = [], []
for dt in bt.TRAIN_2022_EXCLUDED:
    h, m = bt.harney.get(dt), bt.monroe.get(dt)
    j = bt.jesup_daily.get(dt.date())
    if h is None or m is None or j is None: continue
    X_train.append([h, m, h*m])
    Y_train.append(j)
print(f'{len(X_train)} training rows (2022 excluded)')

beta = bt.fit_ols(X_train, Y_train, [1.0]*len(X_train))
print(f'REFIT (train-only): B0={beta[0]:.6f} BH={beta[1]:.6f} BM={beta[2]:.6f} BI={beta[3]:.6f}')

X_test, Y_test = [], []
for dt in bt.all_dates:
    if dt.year != 2022: continue
    h, m = bt.harney.get(dt), bt.monroe.get(dt)
    j = bt.jesup_daily.get(dt.date())
    if h is None or m is None or j is None: continue
    X_test.append([h, m, h*m])
    Y_test.append(j)
print(f'{len(X_test)} test rows (2022 only, held out)')

old_errs = [j - bt.jesup_translate(h, m) for (h, m, _), j in zip(X_test, Y_test)]
new_errs = [j - (beta[0] + beta[1]*h + beta[2]*m + beta[3]*h*m) for (h, m, _), j in zip(X_test, Y_test)]

for label, errs in [('CURRENT baked', old_errs), ('REFIT (train-only)', new_errs)]:
    mean_b = sum(errs)/len(errs)
    rmse = (sum(e*e for e in errs)/len(errs))**0.5
    print(f'{label}: mean_bias={mean_b*12:+.2f}in  RMSE={rmse:.4f}ft  (2022 held-out test)')
