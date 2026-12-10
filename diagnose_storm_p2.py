import sys
import backtest_personal2 as b2
import datetime, csv

storm = sys.argv[1] if len(sys.argv) > 1 else 'Nicole'
K = b2.K
peak_date = b2.peak_dates[storm]
issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * b2.STEP
excl = [b2.exclude_window_for(peak_date)]
train_dates = [dt for dt in b2.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

wek_beta = b2.wekiva_stage1_beta(K, excl)

for name, series in (('harney', b2.harney), ('monroe', b2.monroe)):
    surge_beta = b2.surge_stage1_beta(series, K, excl)
    beta = b2.fit_ahead(series, train_dates, K, wek_beta, surge_beta)
    v, v1 = series.get(issue_dt), series.get(issue_dt - b2.TREND_LOOKBACK_STEPS * b2.STEP)
    rb, frb = b2.trailing_sum(b2.basin, issue_dt), b2.future_sum(b2.basin, issue_dt, K)
    rl, frl = b2.trailing_sum(b2.local, issue_dt), b2.future_sum(b2.local, issue_dt, K)
    wf = b2.wekiva_forecast(wek_beta, issue_dt, K)
    sf = b2.surge_forecast(surge_beta, issue_dt, K)
    terms = [
        ('intercept', beta[0], 1.0), ('level v', beta[1], v), ('trend(1d)', beta[2], v - v1),
        ('trailing basin rain', beta[3], rb), ('future basin rain(9d)', beta[4], frb),
        ('trailing SFB rain', beta[5], rl), ('future SFB rain(9d)', beta[6], frl),
        ('wekiva stage1', beta[7], wf), ('surge stage1', beta[8], sf),
    ]
    print(f'=== {name} === issue_dt={issue_dt}  actual_at_issue={v}')
    total = 0.0
    for tname, b, val in terms:
        c = b * val
        total += c
        print(f'  {tname:<24}{b:>12.5f}{val:>12.3f}{c:>12.3f}')
    print(f'  {"TOTAL (k=36 pred)":<24}{"":>12}{"":>12}{total:>12.3f}')
    print()

print('Actual Harney/Monroe (daily) around', storm, 'peak', peak_date, ':')
with open('jesup_harney_merged.csv', newline='') as f:
    rows = {datetime.date.fromisoformat(r['date']): r for r in csv.DictReader(f)}
for d in sorted(rows):
    if abs((d - peak_date).days) <= 5:
        r = rows[d]
        print(' ', d, 'harney=', r['harney_gage_height_ft'])

monroe_rows = {}
for d in sorted(b2.jesup_daily):
    pass
