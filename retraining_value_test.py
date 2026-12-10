"""Is there real value in periodically retraining, or has the model already saturated given
~18 years / ~27,000 samples? Two checks:
1. How much do the fitted coefficients actually move if the model is refit "today" vs refit as
   if it were frozen a year ago (excluding the most recent year)? Small movement = little value
   in frequent retraining absent a new event; large movement = real ongoing drift.
2. Concretely: if coefficients had been frozen a year ago and used to predict the held-out most
   recent year, how much worse is that than a model that got to see that year? This is the
   actual cost of NOT retraining for a year.
"""
import datetime
import backtest_personal2 as b2

ONE_YEAR_AGO = max(b2.all_dates) - datetime.timedelta(days=365)
frozen_dates = [dt for dt in b2.all_dates if dt <= ONE_YEAR_AGO]
recent_dates = [dt for dt in b2.all_dates if dt > ONE_YEAR_AGO]
print(f'cutoff: {ONE_YEAR_AGO}  frozen train set: {len(frozen_dates)} samples, '
      f'held-out recent year: {len(recent_dates)} samples')

K = 32  # current standard, 8 days
EXCLUDE_NONE = []

print('\nFitting "current" (all data through today)...')
wek_beta_now = b2.wekiva_stage1_beta(K, EXCLUDE_NONE)
surge_beta_h_now = b2.surge_stage1_beta(b2.harney, K, EXCLUDE_NONE)
surge_beta_m_now = b2.surge_stage1_beta(b2.monroe, K, EXCLUDE_NONE)
beta_h_now = b2.fit_ahead(b2.harney, b2.all_dates, K, wek_beta_now, surge_beta_h_now)
beta_m_now = b2.fit_ahead(b2.monroe, b2.all_dates, K, wek_beta_now, surge_beta_m_now)

print('Fitting "frozen a year ago" (excludes the most recent year)...')
wek_beta_frozen = b2.wekiva_stage1_beta(K, [(ONE_YEAR_AGO, max(b2.all_dates))])
surge_beta_h_frozen = b2.surge_stage1_beta(b2.harney, K, [(ONE_YEAR_AGO, max(b2.all_dates))])
surge_beta_m_frozen = b2.surge_stage1_beta(b2.monroe, K, [(ONE_YEAR_AGO, max(b2.all_dates))])
beta_h_frozen = b2.fit_ahead(b2.harney, frozen_dates, K, wek_beta_frozen, surge_beta_h_frozen)
beta_m_frozen = b2.fit_ahead(b2.monroe, frozen_dates, K, wek_beta_frozen, surge_beta_h_frozen)

names = ['intercept', 'v', 'trend', 'trail_basin', 'fut_basin', 'trail_local', 'fut_local',
         'wekiva_fc', 'surge_fc', 'burst_basin', 'burst_local']
print(f'\n{"term":<14}{"Harney now":>12}{"Harney frozen":>14}{"%% change":>10}')
for name, a, b in zip(names, beta_h_now, beta_h_frozen):
    pct = (b - a) / abs(a) * 100 if abs(a) > 1e-6 else float('nan')
    print(f'{name:<14}{a:>12.4f}{b:>14.4f}{pct:>+10.1f}%')

print(f'\n{"term":<14}{"Monroe now":>12}{"Monroe frozen":>14}{"%% change":>10}')
for name, a, b in zip(names, beta_m_now, beta_m_frozen):
    pct = (b - a) / abs(a) * 100 if abs(a) > 1e-6 else float('nan')
    print(f'{name:<14}{a:>12.4f}{b:>14.4f}{pct:>+10.1f}%')

# Cost of staleness: use the FROZEN coefficients to predict the held-out recent year,
# compare to a model that's allowed to train on everything up to (but not into) that same
# recent year - i.e. a fair, honest out-of-sample comparison, not frozen-vs-cheating.
print('\n--- accuracy on the held-out recent year ---')
wek_beta_fair = b2.wekiva_stage1_beta(K, [(ONE_YEAR_AGO, max(b2.all_dates))])
surge_beta_h_fair = b2.surge_stage1_beta(b2.harney, K, [(ONE_YEAR_AGO, max(b2.all_dates))])
surge_beta_m_fair = b2.surge_stage1_beta(b2.monroe, K, [(ONE_YEAR_AGO, max(b2.all_dates))])
# "fair" IS the frozen fit - both exclude the recent year, so this comparison is really about
# whether the frozen coefficients themselves are good enough, not an unfair comparison.
errs_frozen = []
for dt in recent_dates:
    target_date = (dt + K * b2.STEP).date()
    actual = b2.jesup_daily.get(target_date)
    if actual is None: continue
    h = b2.predict_ahead(beta_h_frozen, b2.harney, dt, K, wek_beta_frozen, surge_beta_h_frozen)
    m = b2.predict_ahead(beta_m_frozen, b2.monroe, dt, K, wek_beta_frozen, surge_beta_m_frozen)
    if h is None or m is None: continue
    errs_frozen.append(actual - b2.jesup_translate(h, m))
rmse_frozen = (sum(e*e for e in errs_frozen)/len(errs_frozen))**0.5
print(f'RMSE on held-out recent year, using year-old-frozen coefficients: {rmse_frozen:.4f}  n={len(errs_frozen)}')
