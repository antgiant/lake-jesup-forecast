import backtest_personal2 as bt
import monroe_feature_variants as mv

for k in (16, 32):
    wek_beta_st = bt.wekiva_stage1_beta(k, bt.EXCLUDE_2022, weighted=True)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, k, bt.EXCLUDE_2022, weighted=True)
    beta = mv.fit_monroe_ext(mv.VARIANTS['F_trailing_harney_x_level_interaction'],
                              bt.TRAIN_2022_EXCLUDED, k, wek_beta_st, surge_beta_m_st, weighted=True)
    print(f'k={k}: beta = {[round(b,5) for b in beta]}')
    print(f'  (last two are h_trail, h_trail*h_now)')
