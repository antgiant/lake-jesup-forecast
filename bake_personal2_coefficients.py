"""
One-time computation of Personal 2.0's staged-model coefficients (6-hour resolution, k=1..32
steps = 8 days), mirroring bake_coefficients.py's role for Personal 1.0. Uses EXCLUDE_2022
(held out, matching Personal 1.0's own held-out-test-year convention) so the reported general
2022 RMSE stays a true description of what this deployed model would have produced.

Bakes TWO coefficient sets per k - STORM and ORDINARY (weighted vs unweighted least squares) -
for the regime-switching hybrid: testing across 7 different holdout years (not just 2022) found
magnitude-weighted fitting wins clearly in storm years but LOSES in quiet ones, a genuine
bias-variance tradeoff rather than a universal improvement (see AGENTS.md's "regime-switching
hybrid" section). is_storm_regime() in backtest_personal2.py picks which set to use per issue
time, from signals available at real forecast time (current trend, trailing rain, current
surge) - no future data involved.

Prints Python dict literals ready to paste into predict_jesup_personal2.py.
"""
import backtest_personal2 as b2

WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM = {}, {}, {}, {}, {}
WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY = {}, {}, {}, {}, {}

for k in range(1, b2.MAX_HORIZON_STEPS + 1):
    for weighted, WEK_BETA, SURGE_BETA_H, SURGE_BETA_M, HARNEY_BETA, MONROE_BETA in [
        (True, WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM),
        (False, WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY),
    ]:
        wek_beta = b2.wekiva_stage1_beta(k, b2.EXCLUDE_2022, weighted=weighted)
        surge_beta_h = b2.surge_stage1_beta(b2.harney, k, b2.EXCLUDE_2022, weighted=weighted)
        surge_beta_m = b2.surge_stage1_beta(b2.monroe, k, b2.EXCLUDE_2022, weighted=weighted)
        WEK_BETA[k] = wek_beta
        SURGE_BETA_H[k] = surge_beta_h
        SURGE_BETA_M[k] = surge_beta_m
        HARNEY_BETA[k] = b2.fit_ahead(b2.harney, b2.TRAIN_2022_EXCLUDED, k, wek_beta, surge_beta_h, weighted=weighted)
        MONROE_BETA[k] = b2.fit_ahead(b2.monroe, b2.TRAIN_2022_EXCLUDED, k, wek_beta, surge_beta_m, weighted=weighted)
    print(f'k={k}/{b2.MAX_HORIZON_STEPS} done', flush=True)

def fmt(d, name):
    lines = [f'{name} = {{']
    for k in sorted(d):
        lines.append(f'    {k}: {d[k]!r},')
    lines.append('}')
    return '\n'.join(lines)

with open('baked_personal2_coefficients.py', 'w') as f:
    for name, d in [
        ('WEK_BETA_STORM', WEK_BETA_STORM), ('SURGE_BETA_H_STORM', SURGE_BETA_H_STORM),
        ('SURGE_BETA_M_STORM', SURGE_BETA_M_STORM), ('HARNEY_BETA_STORM', HARNEY_BETA_STORM),
        ('MONROE_BETA_STORM', MONROE_BETA_STORM),
        ('WEK_BETA_ORDINARY', WEK_BETA_ORDINARY), ('SURGE_BETA_H_ORDINARY', SURGE_BETA_H_ORDINARY),
        ('SURGE_BETA_M_ORDINARY', SURGE_BETA_M_ORDINARY), ('HARNEY_BETA_ORDINARY', HARNEY_BETA_ORDINARY),
        ('MONROE_BETA_ORDINARY', MONROE_BETA_ORDINARY),
    ]:
        f.write(fmt(d, name) + '\n\n')
print('wrote baked_personal2_coefficients.py')
