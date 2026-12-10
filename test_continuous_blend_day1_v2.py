"""Idea #1: re-test a CONTINUOUS (not binary) storm-regime blend for day-1 (k=4), now that the
bias-decay fix has changed the error landscape. A continuous blend was tried and REJECTED for
day-1 earlier this session (regressed vs the binary switch) - but that test predates bias-decay.
Uses the SAME severity-based continuous formula already used for day-2+ (BLEND_LOW/BLEND_HIGH),
applied down to k=4 instead of being gated off by DAY1_STEPS."""
import datetime
import backtest_personal2 as bt

K = 4
CUTOFF = 0.15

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

def run(mode):
    test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
    rows = []
    for dt in test_dates:
        target_date = (dt + K * bt.STEP).date()
        actual_now = bt.jesup_daily.get(dt.date())
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue
        h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
        h_st = bt.predict_ahead(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
        m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
        m_st = bt.predict_ahead(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)
        if None in (h_ord, h_st, m_ord, m_st): continue
        if mode == 'binary':
            blend = 1.0 if bt.is_storm_regime(dt) else 0.0
        else:
            h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
            severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
            blend = 0.0 if severity <= bt.BLEND_LOW else (
                1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))
        h = blend * h_st + (1 - blend) * h_ord
        m = blend * m_st + (1 - blend) * m_ord
        pred = bt.jesup_translate(h, m) + bt.decayed_bias(bias, K)
        rows.append((actual_target - actual_now, actual_target - pred))

    rapid = [r for r in rows if abs(r[0]) >= CUTOFF]
    normal = [r for r in rows if abs(r[0]) < CUTOFF]
    print(f'{mode}: RAPID max={max(abs(r[1]) for r in rapid)*12:.1f}in mean={sum(abs(r[1]) for r in rapid)/len(rapid)*12:.1f}in   '
          f'NORMAL mean={sum(abs(r[1]) for r in normal)/len(normal)*12:.2f}in')

run('binary')
run('continuous')
