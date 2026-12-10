import backtest_personal2 as bt
import test_rain_volume_regime as r

for k in (16, 24, 32):
    threshold = r.RAIN_THRESHOLD[k]
    wek_beta_st = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=True)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, k, bt.EXCLUDE_2022, weighted=True)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=True)
    beta_h = r.fit_hard_split(bt.harney, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_h_st, threshold)
    beta_m = r.fit_hard_split(bt.monroe, bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_m_st, threshold)

    # Count training samples in the hard-split population
    n_h = sum(1 for dt in bt.TRAIN_2022_EXCLUDED if (r.rain_volume(dt, k) or 0) >= threshold)
    print(f'k={k} (threshold={threshold}in): n_train_samples={n_h}')
    print(f'  beta_h = {[round(b,4) for b in beta_h]}')
    print(f'  beta_m = {[round(b,4) for b in beta_m]}')
    print()
