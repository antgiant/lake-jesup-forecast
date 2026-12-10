"""Idea #4: rather than trying to fix Ian's point-forecast (confirmed 3 ways to be a genuine
out-of-training-distribution extrapolation limit), flag when a live forecast's own inputs exceed
anything seen in training - honest uncertainty communication instead of a fix. Validate: does a
simple "future rain exceeds the training-set max at this lead time" flag fire for Ian specifically,
without false-alarming on the other, more ordinary rapid-rise cases in the 2022 holdout?
"""
import datetime
import backtest_personal2 as bt

K = 4

# Training-set envelope: max future_sum ever seen (basin + local) at this lead time, over the
# SAME training set the betas are fit on (TRAIN_2022_EXCLUDED) - what a live forecast would
# actually have had available to compare against.
train_frb_max, train_frl_max = 0.0, 0.0
for dt in bt.TRAIN_2022_EXCLUDED:
    k_qpf = min(K, bt.QPF_HORIZON_STEPS)
    frb = bt.future_sum(bt.basin, dt, k_qpf)
    frl = bt.future_sum(bt.local, dt, k_qpf)
    if frb is not None: train_frb_max = max(train_frb_max, frb)
    if frl is not None: train_frl_max = max(train_frl_max, frl)
print(f'Training-set envelope (K={K}): max future basin rain={train_frb_max:.2f}in  max future local rain={train_frl_max:.2f}in')

CUTOFF = 0.15
test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
flagged_rapid, unflagged_rapid, flagged_normal, unflagged_normal = [], [], [], []
for dt in test_dates:
    target_date = (dt + K * bt.STEP).date()
    actual_now = bt.jesup_daily.get(dt.date())
    actual_target = bt.jesup_daily.get(target_date)
    if actual_now is None or actual_target is None: continue
    realized = actual_target - actual_now
    k_qpf = min(K, bt.QPF_HORIZON_STEPS)
    frb = bt.future_sum(bt.basin, dt, k_qpf)
    frl = bt.future_sum(bt.local, dt, k_qpf)
    if frb is None or frl is None: continue
    out_of_envelope = frb > train_frb_max or frl > train_frl_max
    bucket = (flagged_rapid if out_of_envelope else unflagged_rapid) if abs(realized) >= CUTOFF else \
             (flagged_normal if out_of_envelope else unflagged_normal)
    bucket.append((dt, frb, frl, realized))

print(f'\nRAPID-rise samples: {len(flagged_rapid)} flagged out-of-envelope, {len(unflagged_rapid)} not flagged')
for dt, frb, frl, realized in flagged_rapid:
    print(f'  FLAGGED: {dt}  frb={frb:.2f}in frl={frl:.2f}in  realized_change={realized:+.2f}ft')
print(f'\nNORMAL-day samples: {len(flagged_normal)} flagged out-of-envelope (false positives), {len(unflagged_normal)} not flagged')
for dt, frb, frl, realized in flagged_normal:
    print(f'  FALSE POSITIVE: {dt}  frb={frb:.2f}in frl={frl:.2f}in  realized_change={realized:+.2f}ft')
