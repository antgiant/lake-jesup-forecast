import backtest_personal2 as b2
import datetime

K = b2.K
peak_date = b2.peak_dates['Ian']
issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * b2.STEP
excl = [b2.exclude_window_for(peak_date)]
train_dates = [dt for dt in b2.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

wek_beta = b2.wekiva_stage1_beta(K, excl)
surge_beta_h = b2.surge_stage1_beta(b2.harney, K, excl)
beta_h = b2.fit_ahead(b2.harney, train_dates, K, wek_beta, surge_beta_h)

v_h, v1_h = b2.harney.get(issue_dt), b2.harney.get(issue_dt - b2.STEP)
rb, frb = b2.trailing_sum(b2.basin, issue_dt), b2.future_sum(b2.basin, issue_dt, K)
rl, frl = b2.trailing_sum(b2.local, issue_dt), b2.future_sum(b2.local, issue_dt, K)
wf = b2.wekiva_forecast(wek_beta, issue_dt, K)
sf = b2.surge_forecast(surge_beta_h, issue_dt, K)

terms = [
    ('intercept', beta_h[0], 1.0),
    ('level v_h', beta_h[1], v_h),
    ('trend', beta_h[2], v_h - v1_h),
    ('trailing basin rain', beta_h[3], rb),
    ('future basin rain (9d)', beta_h[4], frb),
    ('trailing local(SFB) rain', beta_h[5], rl),
    ('future local(SFB) rain (9d)', beta_h[6], frl),
    ('wekiva stage1 forecast', beta_h[7], wf),
    ('surge stage1 forecast', beta_h[8], sf),
]
print(f'issue_dt={issue_dt}  peak_date={peak_date}  actual_harney_at_issue={v_h}')
total = 0.0
for name, beta, val in terms:
    c = beta * val
    total += c
    print(f'{name:<30}{beta:>12.5f}{val:>12.3f}{c:>12.3f}')
print(f'{"TOTAL (harney k=36 pred)":<30}{"":>12}{"":>12}{total:>12.3f}')

# compare: what did the ACTUAL harney look like around the peak date (ground truth daily csv)?
print()
print('Actual Harney (daily) around Ian peak:')
for d in sorted(b2.jesup_daily):
    if abs((d - peak_date).days) <= 2:
        pass
import csv
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        d = datetime.date.fromisoformat(row['date'])
        if abs((d - peak_date).days) <= 3 and row['harney_gage_height_ft']:
            print(' ', d, row['harney_gage_height_ft'])
