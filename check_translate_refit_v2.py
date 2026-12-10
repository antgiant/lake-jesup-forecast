"""v2: the CSV-based refit matched daily rows and found the formula is already near-optimal
(mean_bias +0.04in, barely different from a fresh refit) - but that doesn't match the documented
+1.06in same-day bias from check_translate_same_day_bias.py. That number came from live_bias()'s
OWN convention: 6-hourly instantaneous harney.get(dt)/monroe.get(dt) vs jesup_daily.get(dt.date()),
not a once-daily CSV row. Redo using that exact convention to reconcile, and refit against it too.
"""
import backtest_personal2 as bt

X, Y = [], []
for dt in bt.all_dates:
    h, m = bt.harney.get(dt), bt.monroe.get(dt)
    j = bt.jesup_daily.get(dt.date())
    if h is None or m is None or j is None: continue
    X.append([h, m, h*m])
    Y.append(j)
print(f'{len(X)} 6-hourly (h,m) vs same-day jesup rows')

old_errs = [j - bt.jesup_translate(h, m) for (h, m, _), j in zip(X, Y)]
mean_old = sum(old_errs)/len(old_errs)
rmse_old = (sum(e*e for e in old_errs)/len(old_errs))**0.5
print(f'CURRENT formula (6-hourly convention): mean_bias={mean_old*12:+.2f}in  RMSE={rmse_old:.4f}ft')

beta = bt.fit_ols(X, Y, [1.0]*len(X))
print(f'\nREFIT (6-hourly convention): B0={beta[0]:.6f} BH={beta[1]:.6f} BM={beta[2]:.6f} BI={beta[3]:.6f}')
print(f'CURRENT BAKED: JB0={bt.JB0} JBH={bt.JBH} JBM={bt.JBM} JBI={bt.JBI}')

new_errs = [j - (beta[0] + beta[1]*h + beta[2]*m + beta[3]*h*m) for (h, m, _), j in zip(X, Y)]
mean_new = sum(new_errs)/len(new_errs)
rmse_new = (sum(e*e for e in new_errs)/len(new_errs))**0.5
print(f'REFIT formula:   mean_bias={mean_new*12:+.2f}in  RMSE={rmse_new:.4f}ft')
