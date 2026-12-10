"""Bake the training-set rain envelope (max future_sum ever seen at each lead time k, over
TRAIN_2022_EXCLUDED) for the out-of-envelope flag (idea #4) - validated in test_envelope_flag.py
(0 false positives across 1381 normal-day samples, correctly flags Ian's onset with no other
false alarms). One scalar pair per k, matching this project's existing bake-once-offline pattern
(bake_personal2_coefficients.py).
"""
import backtest_personal2 as bt

print('TRAIN_FRB_MAX = {')
for k in range(1, bt.MAX_HORIZON_STEPS + 1):
    k_qpf = min(k, bt.QPF_HORIZON_STEPS)
    mx = 0.0
    for dt in bt.TRAIN_2022_EXCLUDED:
        v = bt.future_sum(bt.basin, dt, k_qpf)
        if v is not None: mx = max(mx, v)
    print(f'    {k}: {mx:.3f},')
print('}')

print('TRAIN_FRL_MAX = {')
for k in range(1, bt.MAX_HORIZON_STEPS + 1):
    k_qpf = min(k, bt.QPF_HORIZON_STEPS)
    mx = 0.0
    for dt in bt.TRAIN_2022_EXCLUDED:
        v = bt.future_sum(bt.local, dt, k_qpf)
        if v is not None: mx = max(mx, v)
    print(f'    {k}: {mx:.3f},')
print('}')
