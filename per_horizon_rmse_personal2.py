"""
Empirical per-6h-step RMSE curve for Personal 2.0, the 6-hourly analog of per_horizon_rmse.json.
Reuses the already-baked (held-out-2022) coefficients from bake_personal2_coefficients.py rather
than refitting - those were fit with the exact same EXCLUDE_2022 convention this evaluation needs.

Uses the regime-switching hybrid (is_storm_regime() picks STORM vs ORDINARY coefficients per
issue time, same as production) so this curve - which feeds the published chart's percentile
bands - describes what the deployed model actually produces, not a single fixed regime.
"""
import json
import backtest_personal2 as b2
from baked_personal2_coefficients import (
    WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM,
    WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY,
)

test2022 = [dt for dt in b2.all_dates if dt.year == 2022]

curve = {}
print(f'{"k (6h steps)":>12}{"days":>7}{"RMSE":>8}{"n":>7}')
for k in range(1, b2.MAX_HORIZON_STEPS + 1):
    errs = []
    for dt in test2022:
        target_date = (dt + k * b2.STEP).date()
        actual = b2.jesup_daily.get(target_date)
        if actual is None: continue
        storm = b2.is_storm_regime(dt)
        wek_beta = (WEK_BETA_STORM if storm else WEK_BETA_ORDINARY)[k]
        surge_beta_h = (SURGE_BETA_H_STORM if storm else SURGE_BETA_H_ORDINARY)[k]
        surge_beta_m = (SURGE_BETA_M_STORM if storm else SURGE_BETA_M_ORDINARY)[k]
        beta_h = (HARNEY_BETA_STORM if storm else HARNEY_BETA_ORDINARY)[k]
        beta_m = (MONROE_BETA_STORM if storm else MONROE_BETA_ORDINARY)[k]
        h = b2.predict_ahead(beta_h, b2.harney, dt, k, wek_beta, surge_beta_h)
        m = b2.predict_ahead(beta_m, b2.monroe, dt, k, wek_beta, surge_beta_m)
        if h is None or m is None: continue
        errs.append(actual - b2.jesup_translate(h, m))
    if errs:
        rmse = (sum(e*e for e in errs)/len(errs))**0.5
        curve[k] = rmse
        print(f'{k:>12}{k/4:>7.2f}{rmse:>8.3f}{len(errs):>7}')

json.dump(curve, open('per_horizon_rmse_personal2.json', 'w'))
print('\nwrote per_horizon_rmse_personal2.json')
