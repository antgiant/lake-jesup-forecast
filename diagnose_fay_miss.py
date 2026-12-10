"""Quick diagnostic: now that Nicole is fixed, Fay is the single worst case relative to the
user's 3-inch max-error target (-0.41 ft = 4.9 in). Check whether this is a genuinely new,
fixable gap or just the known, already-accepted cost of magnitude-weighted fitting (documented:
"Fay, Irma, and Nicole each get mildly worse" when weighted LS was introduced to fix Milton/Ian).
"""
import datetime
import backtest_personal2 as bt

K = bt.K
peak_date = bt.peak_dates['TS Fay']
issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * bt.STEP
print(f'Fay peak date: {peak_date}, issue time: {issue_dt}')
print(f'storm regime at issue time: {bt.is_storm_regime(issue_dt)}')

excl = [bt.exclude_window_for(peak_date)]
train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

for weighted, label in [(True, 'weighted (storm)'), (False, 'unweighted (ordinary)')]:
    wek_beta = bt.wekiva_stage1_beta(K, excl, weighted=weighted)
    surge_beta_h = bt.surge_stage1_beta(bt.harney, K, excl, weighted=weighted)
    surge_beta_m = bt.surge_stage1_beta(bt.monroe, K, excl, weighted=weighted)
    beta_h = bt.fit_ahead(bt.harney, train_dates, K, wek_beta, surge_beta_h, weighted=weighted)
    beta_m = bt.fit_ahead(bt.monroe, train_dates, K, wek_beta, surge_beta_m, weighted=weighted)
    h = bt.predict_ahead(beta_h, bt.harney, issue_dt, K, wek_beta, surge_beta_h)
    m = bt.predict_ahead(beta_m, bt.monroe, issue_dt, K, wek_beta, surge_beta_m)
    pred = bt.jesup_translate(h, m)
    actual = bt.jesup_daily[peak_date]
    print(f'{label}: harney_pred={h:.2f} monroe_pred={m:.2f} jesup_pred={pred:.2f} actual={actual:.2f} miss={actual-pred:+.2f}')

print()
f = bt.featset(issue_dt, K, bt.wekiva_stage1_beta(K, excl), bt.surge_stage1_beta(bt.harney, K, excl))
print('featset at issue time [rb, frb, rl, frl, wf, sf, burst_b, burst_l, late_b, late_l]:')
print('  ', [round(x, 3) if x is not None else None for x in f])
print(f'  harney v={bt.harney.get(issue_dt):.2f}  trend={bt.harney.get(issue_dt) - bt.harney.get(issue_dt - bt.TREND_LOOKBACK_STEPS*bt.STEP):.3f}')
print(f'  monroe v={bt.monroe.get(issue_dt):.2f}  trend={bt.monroe.get(issue_dt) - bt.monroe.get(issue_dt - bt.TREND_LOOKBACK_STEPS*bt.STEP):.3f}')

print()
print('Harney/Monroe actual trajectory from issue_dt to peak (every 8 steps = 2 days):')
for i in range(0, K + 1, 8):
    dt = issue_dt + i * bt.STEP
    hv, mv = bt.harney.get(dt), bt.monroe.get(dt)
    print(f'  +{i:2d} steps ({i/4:.1f}d): harney={hv}  monroe={mv}')
