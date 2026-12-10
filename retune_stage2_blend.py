import joint_retune_harness as h
h.apply_translate()
COMBOS = [(0.1, 0.5), (0.25, 1.0), (0.5, 1.5), (1.0, 2.5), (0.05, 0.25), (0.05, 0.75), (0.15, 0.75)]
for lo, hi in COMBOS:
    h.run_full(None, lo, hi, days=range(2, 9), label=f'blend={lo}/{hi}')
