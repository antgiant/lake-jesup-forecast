"""Clean per-horizon bend-location table: for each day 1-8, bin ordinary-only error by forecast
rain volume (future_sum basin+local) and report where mean|err| roughly doubles between
consecutive reliable (n>=20) buckets - gives the real per-k threshold to use for a rain-volume-
triggered storm regime, rather than guessing/interpolating from a few spot checks.
"""
import backtest_personal2 as bt

BUCKETS = [0, 2, 4, 6, 8, 10, 12, 15, 18, 20, 25, 30, 40, 60]

for day in range(1, 9):
    k = day * 4
    wek_beta_ord = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=False)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=False)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=False)
    beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_h_ord, weighted=False)
    beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_ord, surge_beta_m_ord, weighted=False)

    rows = []
    for dt in bt.all_dates:
        k_qpf = min(k, bt.QPF_HORIZON_STEPS)
        frb = bt.future_sum(bt.basin, dt, k_qpf)
        frl = bt.future_sum(bt.local, dt, k_qpf)
        if frb is None or frl is None: continue
        rain_vol = frb + frl
        target_date = (dt + k * bt.STEP).date()
        actual_now = bt.jesup_daily.get(dt.date())
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue
        h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, k, wek_beta_ord, surge_beta_h_ord)
        m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, k, wek_beta_ord, surge_beta_m_ord)
        if h_ord is None or m_ord is None: continue
        pred = bt.jesup_translate(h_ord, m_ord) + bt.decayed_bias(bias, k)
        rows.append((rain_vol, actual_target - pred))

    print(f'--- day {day} (k={k}) ---')
    prev_mean, prev_n, bend_reported = None, None, False
    for lo, hi in zip(BUCKETS, BUCKETS[1:] + [float('inf')]):
        bucket = [r for r in rows if lo <= r[0] < hi]
        if not bucket: continue
        errs = [abs(e) for _, e in bucket]
        mean_e = sum(errs) / len(errs)
        n = len(bucket)
        flag = ''
        if prev_mean and n >= 15 and prev_n >= 15 and mean_e >= 1.8 * prev_mean and not bend_reported:
            flag = '  <-- BEND'
            bend_reported = True
        label = f'{lo}-{hi}' if hi != float('inf') else f'{lo}+'
        print(f'  {label:>8}in: n={n:>4}  mean|err|={mean_e*12:>6.2f}in{flag}')
        prev_mean, prev_n = mean_e, n
