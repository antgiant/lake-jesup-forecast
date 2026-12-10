"""Does the regime-switching hybrid actually get 'best of both' - not much worse than weighted
in storm years, not much worse than unweighted in quiet years - or does it end up a mediocre
compromise? Tests all 3 approaches (weighted-only, unweighted-only, regime-hybrid) across the
same 7 holdout years used to find the problem in the first place."""
import backtest_personal2 as b2

K = 32
HOLDOUT_YEARS = [2010, 2015, 2017, 2019, 2021, 2022, 2024]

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

def predict_one(betas, dt, mode):
    if mode == 'hybrid':
        mode = 'w' if b2.is_storm_regime(dt) else 'u'
    h = b2.predict_ahead(betas[f'bh_{mode}'], b2.harney, dt, K, betas[f'wek_{mode}'], betas[f'sh_{mode}'])
    m = b2.predict_ahead(betas[f'bm_{mode}'], b2.monroe, dt, K, betas[f'wek_{mode}'], betas[f'sm_{mode}'])
    return h, m

print(f'{"year":>6}{"n":>6}{"weighted":>10}{"unweighted":>12}{"hybrid":>10}{"hybrid vs better of the two":>28}')
for year in HOLDOUT_YEARS:
    import datetime
    excl = [(datetime.datetime(year,1,1), datetime.datetime(year,12,31,23,59))]
    train_dates = [dt for dt in b2.all_dates if dt.year != year]
    test_dates = [dt for dt in b2.all_dates if dt.year == year]
    betas = fit_both(train_dates, excl)

    errs = {'w': [], 'u': [], 'hybrid': []}
    for dt in test_dates:
        target_date = (dt + K * b2.STEP).date()
        actual = b2.jesup_daily.get(target_date)
        if actual is None: continue
        for mode in ['w', 'u', 'hybrid']:
            h, m = predict_one(betas, dt, mode)
            if h is None or m is None: continue
            errs[mode].append(actual - b2.jesup_translate(h, m))

    rmse_w = (sum(e*e for e in errs['w'])/len(errs['w']))**0.5
    rmse_u = (sum(e*e for e in errs['u'])/len(errs['u']))**0.5
    rmse_h = (sum(e*e for e in errs['hybrid'])/len(errs['hybrid']))**0.5
    best = min(rmse_w, rmse_u)
    vs_best = (rmse_h - best) / best * 100
    print(f'{year:>6}{len(errs["w"]):>6}{rmse_w:>10.4f}{rmse_u:>12.4f}{rmse_h:>10.4f}{vs_best:>+28.1f}%')
