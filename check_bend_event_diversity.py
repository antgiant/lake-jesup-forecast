"""Does the apparent bend at ~12-15in (k=16/day4) reflect genuine diversity across multiple
storms, or is it still effectively just Ian (and maybe one other event) in different k-window
clothing? List the distinct CALENDAR DATES present in each high-volume bucket - consecutive
6-hourly issue times from the same storm shouldn't count as separate "events."
"""
import datetime
import backtest_personal2 as bt

K = 16
wek_beta_ord = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=False)
surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=False)
surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=False)
beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_h_ord, weighted=False)
beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_m_ord, weighted=False)

rows = []
for dt in bt.all_dates:
    k_qpf = min(K, bt.QPF_HORIZON_STEPS)
    frb = bt.future_sum(bt.basin, dt, k_qpf)
    frl = bt.future_sum(bt.local, dt, k_qpf)
    if frb is None or frl is None: continue
    rain_vol = frb + frl
    target_date = (dt + K * bt.STEP).date()
    actual_now = bt.jesup_daily.get(dt.date())
    actual_target = bt.jesup_daily.get(target_date)
    bias = bt.live_bias(dt)
    if actual_now is None or actual_target is None or bias is None: continue
    h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
    m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
    if h_ord is None or m_ord is None: continue
    pred = bt.jesup_translate(h_ord, m_ord) + bt.decayed_bias(bias, K)
    err = actual_target - pred
    rows.append((rain_vol, err, dt))

for lo, hi in [(10, 12), (12, 15), (15, 20), (20, 30), (30, float('inf'))]:
    bucket = [r for r in rows if lo <= r[0] < hi]
    dates_in_bucket = sorted(set(dt.date() for _, _, dt in bucket))
    # Group consecutive calendar dates into "events" (gaps of >3 days = separate events)
    events = []
    for d in dates_in_bucket:
        if events and (d - events[-1][-1]).days <= 3:
            events[-1].append(d)
        else:
            events.append([d])
    print(f'rain {lo}-{hi if hi != float("inf") else "inf"}in: n={len(bucket)} samples, '
          f'{len(dates_in_bucket)} distinct dates, {len(events)} distinct events:')
    for ev in events:
        print(f'    {ev[0]} to {ev[-1]} ({len(ev)} days)')
