"""Every weighted-vs-unweighted comparison so far has used 2022 as the sole holdout - which
happens to contain 2 of our 5 named storms (Ian, Nicole), a year magnitude-weighting should
disproportionately favor. Tests several different holdout years - storm years and quiet years -
to see whether weighted least squares' advantage is a general property or an artifact of testing
on 2022 specifically. K=32 (8 days), the current standard."""
import backtest_personal2 as b2

K = 32
HOLDOUT_YEARS = [2010, 2015, 2017, 2019, 2021, 2022, 2024]  # mix of quiet years + storm years
# 2017: Irma. 2022: Ian+Nicole. 2024: Milton. 2010/2015/2019/2021: no named storm in this project's list.

def run(weighted, year):
    if weighted:
        b2.magnitude_weight = lambda delta: max(0.1, abs(delta))
    else:
        b2.magnitude_weight = lambda delta: 1.0
    excl = [(__import__('datetime').datetime(year,1,1), __import__('datetime').datetime(year,12,31,23,59))]
    train_dates = [dt for dt in b2.all_dates if dt.year != year]
    test_dates = [dt for dt in b2.all_dates if dt.year == year]
    wek_beta = b2.wekiva_stage1_beta(K, excl)
    surge_beta_h = b2.surge_stage1_beta(b2.harney, K, excl)
    surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, excl)
    beta_h = b2.fit_ahead(b2.harney, train_dates, K, wek_beta, surge_beta_h)
    beta_m = b2.fit_ahead(b2.monroe, train_dates, K, wek_beta, surge_beta_m)
    errs = []
    for dt in test_dates:
        target_date = (dt + K * b2.STEP).date()
        actual = b2.jesup_daily.get(target_date)
        if actual is None: continue
        h = b2.predict_ahead(beta_h, b2.harney, dt, K, wek_beta, surge_beta_h)
        m = b2.predict_ahead(beta_m, b2.monroe, dt, K, wek_beta, surge_beta_m)
        if h is None or m is None: continue
        errs.append(actual - b2.jesup_translate(h, m))
    if not errs:
        return None, 0
    rmse = (sum(e*e for e in errs)/len(errs))**0.5
    return rmse, len(errs)

print(f'{"year":>6}{"n":>6}{"weighted RMSE":>15}{"unweighted RMSE":>17}{"weighted wins by":>18}')
for year in HOLDOUT_YEARS:
    rmse_w, n = run(True, year)
    rmse_u, _ = run(False, year)
    if rmse_w is None:
        print(f'{year:>6}  no data'); continue
    pct = (rmse_u - rmse_w) / rmse_u * 100
    print(f'{year:>6}{n:>6}{rmse_w:>15.4f}{rmse_u:>17.4f}{pct:>+17.1f}%')
