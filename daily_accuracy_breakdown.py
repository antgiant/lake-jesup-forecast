"""User clarification: the 3-inch max-error (rapid rise) / 0.25-inch average-error (slow/normal)
targets are specifically for the 1-DAY-OUT horizon, not the 8-day one this session has focused
on - larger error is accepted further out. Nobody has measured accuracy broken out this way
before (every existing backtest reports one blended number). This does, at K=4 steps (1 day),
across every ordinary 6-hourly issue time in 2022 (held out from training, same convention as
every other general-accuracy check in this project) - not just the 5 named storms - using the
REGIME HYBRID (what's actually live), classifying each sample as "rapid rise" or "slow/normal"
by its own REALIZED Jesup change magnitude (ground truth, for evaluation purposes only).
"""
import datetime
import backtest_personal2 as bt

K = 4  # 1 day = 4 six-hour steps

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
    target_dt = dt + K * bt.STEP
    target_date = target_dt.date()
    actual_now = bt.jesup_daily.get(now_date)
    actual_target = bt.jesup_daily.get(target_date)
    if actual_now is None or actual_target is None:
        continue
    storm = bt.is_storm_regime(dt)
    if storm:
        h = bt.predict_ahead(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
        m = bt.predict_ahead(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)
    else:
        h = bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
        m = bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
    if h is None or m is None:
        continue
    pred = bt.jesup_translate(h, m)
    realized_change = actual_target - actual_now
    error = actual_target - pred
    rows.append((dt, realized_change, error, storm))

print(f'n={len(rows)} samples (2022, K=4 steps = 1 day)')

changes = sorted(abs(r[1]) for r in rows)
print(f'realized |change| distribution: median={changes[len(changes)//2]:.3f}  '
      f'p90={changes[int(len(changes)*0.9)]:.3f}  p95={changes[int(len(changes)*0.95)]:.3f}  '
      f'p99={changes[int(len(changes)*0.99)]:.3f}  max={changes[-1]:.3f}')

for cutoff in (0.1, 0.15, 0.2, 0.25, 0.3):
    rapid = [r for r in rows if abs(r[1]) >= cutoff]
    normal = [r for r in rows if abs(r[1]) < cutoff]
    if not rapid or not normal:
        continue
    max_err_rapid = max(abs(r[2]) for r in rapid)
    mean_err_normal = sum(abs(r[2]) for r in normal) / len(normal)
    mean_abs_err_rapid = sum(abs(r[2]) for r in rapid) / len(rapid)
    print(f'\ncutoff={cutoff:.2f} ft/day  (rapid n={len(rapid)}, normal n={len(normal)})')
    print(f'  RAPID:  max|error|={max_err_rapid:.3f} ft ({max_err_rapid*12:.1f} in)  '
          f'mean|error|={mean_abs_err_rapid:.3f} ft ({mean_abs_err_rapid*12:.1f} in)')
    print(f'  NORMAL: mean|error|={mean_err_normal:.3f} ft ({mean_err_normal*12:.2f} in)')

print('\nTargets: rapid max error <= 3 in (0.25 ft); normal mean error <= 0.25 in (0.0208 ft)')

print('\nWorst 10 errors overall, with realized change and regime:')
worst = sorted(rows, key=lambda r: -abs(r[2]))[:10]
for dt, chg, err, storm in worst:
    print(f'  {dt}  realized_change={chg:+.2f} ft  error={err:+.3f} ft ({err*12:+.1f} in)  '
          f'regime={"STORM" if storm else "ordinary"}')
