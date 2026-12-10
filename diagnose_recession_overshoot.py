"""Isolate WHERE the recession-phase overshoot comes from: is it a stale/slow Harney-Monroe NWS
input, or do the storm-regime (weighted) beta coefficients themselves over-predict relative to the
ordinary (unweighted) coefficients even when fed the SAME, already-correctly-declining Harney/
Monroe values? Check issue times right at/after Ian's crest (2022-09-29, 2022-09-30) at k=8
(2 days out) - short enough lead that h_now/m_now are fresh, real, already-declining values.
"""
import datetime
import backtest_personal2 as bt

K = 8  # 2 days out

for dt_str in ['2022-09-29 00:00:00', '2022-09-29 18:00:00', '2022-09-30 00:00:00', '2022-09-30 06:00:00']:
    dt = datetime.datetime.fromisoformat(dt_str)
    wek_beta_ord = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=False)
    wek_beta_st = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=True)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=False)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=True)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=False)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=True)
    beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_h_ord, weighted=False)
    beta_h_st = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_h_st, weighted=True)
    beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_m_ord, weighted=False)
    beta_m_st = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_m_st, weighted=True)

    h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
    h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
    h_st = bt.predict_ahead(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
    m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
    m_st = bt.predict_ahead(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)

    target_date = (dt + K * bt.STEP).date()
    h_actual_target = bt.harney.get(dt + K * bt.STEP)
    m_actual_target = bt.monroe.get(dt + K * bt.STEP)

    severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
    blend = 0.0 if severity <= bt.BLEND_LOW else (
        1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))

    bias = bt.live_bias(dt)
    h_blend = blend * h_st + (1 - blend) * h_ord
    m_blend = blend * m_st + (1 - blend) * m_ord
    pred_actual_blend = bt.jesup_translate(h_blend, m_blend) + bias
    pred_pure_ord = bt.jesup_translate(h_ord, m_ord) + bias  # what if blend had stayed 0 (ordinary only)?
    jesup_actual_now = bt.jesup_daily.get(dt.date())
    jesup_actual_target = bt.jesup_daily.get(target_date)
    err_blend = (jesup_actual_target - pred_actual_blend) if jesup_actual_target is not None else None
    err_ord = (jesup_actual_target - pred_pure_ord) if jesup_actual_target is not None else None

    print(f'--- issue {dt}  (target {target_date}, 2 days out) ---')
    print(f'  Harney:  now={h_now:.2f}  ord_pred={h_ord:.2f}  st_pred={h_st:.2f}  ACTUAL_at_target={h_actual_target}')
    print(f'  Monroe:  now={m_now:.2f}  ord_pred={m_ord:.2f}  st_pred={m_st:.2f}  ACTUAL_at_target={m_actual_target}')
    print(f'  severity={severity:.3f}  blend={blend:.3f}  bias={bias:+.3f}')
    print(f'  pred (ACTUAL blend used)={pred_actual_blend:.3f}  pred (if ordinary-only, blend=0)={pred_pure_ord:.3f}')
    print(f'  Jesup actual_now={jesup_actual_now}  actual_target={jesup_actual_target}')
    if err_blend is not None:
        print(f'  ERROR with actual blend: {err_blend:+.3f} ft ({err_blend*12:+.1f} in)   '
              f'ERROR if ordinary-only: {err_ord:+.3f} ft ({err_ord*12:+.1f} in)')
    print()
