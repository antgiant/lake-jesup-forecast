"""Normal-bucket mean|error| is 1.07-1.09 in vs the user's 0.25 in target - a ~4x gap, but across
~1,400 samples, not one outlier. Check whether this is a broad small bias (many samples all
somewhat off) or concentrated in a worse subset - guides whether a global tweak (e.g. shorter
trend lookback at K=4 specifically) could move the whole distribution, vs needing per-case fixes.
"""
import datetime
import backtest_personal2 as bt

K = 4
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

test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
rows = []
for dt in test_dates:
    now_date = dt.date()
    target_date = (dt + K * bt.STEP).date()
    actual_now = bt.jesup_daily.get(now_date)
    actual_target = bt.jesup_daily.get(target_date)
    if actual_now is None or actual_target is None: continue
    storm = bt.is_storm_regime(dt)
    if storm:
        h = bt.predict_ahead(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
        m = bt.predict_ahead(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)
    else:
        h = bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
        m = bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
    if h is None or m is None: continue
    pred = bt.jesup_translate(h, m)
    rows.append((dt, actual_target - actual_now, actual_target - pred, storm))

cutoff = 0.15
normal = [r for r in rows if abs(r[1]) < cutoff]
abs_errs = sorted(abs(r[2]) for r in normal)
n = len(abs_errs)
print(f'NORMAL bucket, n={n}')
for p in (0.25, 0.5, 0.75, 0.9, 0.95, 0.99):
    print(f'  p{int(p*100)}: {abs_errs[int(n*p)]*12:.2f} in')
print(f'  mean: {sum(abs_errs)/n*12:.2f} in')

signed_errs = [r[2] for r in normal]
mean_signed = sum(signed_errs) / len(signed_errs)
print(f'  mean SIGNED error: {mean_signed*12:+.2f} in (systematic bias direction)')

# Is error correlated with jesup's own current level (e.g. worse at high water)?
import statistics
levels = [bt.jesup_daily.get(r[0].date()) for r in normal]
pairs = [(lv, abs(r[2])) for lv, r in zip(levels, normal) if lv is not None]
pairs.sort(key=lambda p: p[0])
tercile = len(pairs) // 3
low_t = pairs[:tercile]; mid_t = pairs[tercile:2*tercile]; high_t = pairs[2*tercile:]
for name, t in [('low third', low_t), ('mid third', mid_t), ('high third', high_t)]:
    print(f'  {name} jesup level: mean|error|={sum(e for _,e in t)/len(t)*12:.2f} in  '
          f'(level range {t[0][0]:.2f}-{t[-1][0]:.2f})')
