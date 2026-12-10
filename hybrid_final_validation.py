"""Final validation of the deployed regime-switching hybrid: general 2022 RMSE and the
full-window 5-storm test, using the SAME discipline as every other reported number in this
project, with the hybrid's regime detector choosing weighted vs unweighted per issue time."""
import backtest_personal2 as b2

K = 32

def fit_both(train_dates, excl):
    wek_w = b2.wekiva_stage1_beta(K, excl, weighted=True)
    wek_u = b2.wekiva_stage1_beta(K, excl, weighted=False)
    sh_w = b2.surge_stage1_beta(b2.harney, K, excl, weighted=True)
    sh_u = b2.surge_stage1_beta(b2.harney, K, excl, weighted=False)
    sm_w = b2.surge_stage1_beta(b2.monroe, K, excl, weighted=True)
    sm_u = b2.surge_stage1_beta(b2.monroe, K, excl, weighted=False)
    bh_w = b2.fit_ahead(b2.harney, train_dates, K, wek_w, sh_w, weighted=True)
    bh_u = b2.fit_ahead(b2.harney, train_dates, K, wek_u, sh_u, weighted=False)
    bm_w = b2.fit_ahead(b2.monroe, train_dates, K, wek_w, sm_w, weighted=True)
    bm_u = b2.fit_ahead(b2.monroe, train_dates, K, wek_u, sm_u, weighted=False)
    return dict(wek_w=wek_w, wek_u=wek_u, sh_w=sh_w, sh_u=sh_u, sm_w=sm_w, sm_u=sm_u,
                bh_w=bh_w, bh_u=bh_u, bm_w=bm_w, bm_u=bm_u)

def predict_hybrid(betas, dt):
    mode = 'w' if b2.is_storm_regime(dt) else 'u'
    h = b2.predict_ahead(betas[f'bh_{mode}'], b2.harney, dt, K, betas[f'wek_{mode}'], betas[f'sh_{mode}'])
    m = b2.predict_ahead(betas[f'bm_{mode}'], b2.monroe, dt, K, betas[f'wek_{mode}'], betas[f'sm_{mode}'])
    return h, m

print('--- full-window 5-storm test (hybrid) ---')
all_miss = []
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    excl = [b2.exclude_window_for(peak_date)]
    train_dates = [dt for dt in b2.all_dates if not (excl[0][0] <= dt <= excl[0][1])]
    betas = fit_both(train_dates, excl)
    window_dates = [dt for dt in b2.all_dates if abs((dt.date() - peak_date).days) <= win]
    misses = []
    for dt in window_dates:
        target_date = (dt + K * b2.STEP).date()
        actual = b2.jesup_daily.get(target_date)
        if actual is None: continue
        h, m = predict_hybrid(betas, dt)
        if h is None or m is None: continue
        misses.append(actual - b2.jesup_translate(h, m))
    if not misses: continue
    ma = sum(abs(x) for x in misses) / len(misses)
    all_miss.extend(misses)
    print(f'{label:<10}{len(misses):>5}{ma:>10.3f}')
print(f'\nacross all 5 storm windows combined (n={len(all_miss)}): mean|miss| = {sum(abs(x) for x in all_miss)/len(all_miss):.4f}')

print('\n--- general accuracy (2022 held out, hybrid) ---')
test2022 = [dt for dt in b2.all_dates if dt.year == 2022]
betas = fit_both(b2.TRAIN_2022_EXCLUDED, b2.EXCLUDE_2022)
errs = []
for dt in test2022:
    target_date = (dt + K * b2.STEP).date()
    actual = b2.jesup_daily.get(target_date)
    if actual is None: continue
    h, m = predict_hybrid(betas, dt)
    if h is None or m is None: continue
    errs.append(actual - b2.jesup_translate(h, m))
rmse = (sum(e*e for e in errs)/len(errs))**0.5
print(f'general 2022 RMSE = {rmse:.4f}  n={len(errs)}')
