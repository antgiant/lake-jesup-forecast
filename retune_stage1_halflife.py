import joint_retune_harness as h
h.apply_translate()
for hl in [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, None]:
    h.run_full(hl, 0.1, 0.5, label=f'hl={hl}')
