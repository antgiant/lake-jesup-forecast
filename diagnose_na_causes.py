import datetime
import backtest_personal2 as bt

cases = [
    ('TS Fay', datetime.date(2008, 9, 3), [1, 2, 3, 4, 5, 6]),
    ('Ian', datetime.date(2022, 10, 8), [5, 6, 7]),
]

for label, peak_date, days in cases:
    print(f'--- {label} (peak {peak_date}) ---')
    for day in days:
        k = day * 4
        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - k * bt.STEP
        checks = {
            'harney@issue': bt.harney.get(issue_dt),
            'harney@trend': bt.harney.get(issue_dt - bt.TREND_LOOKBACK_STEPS * bt.STEP),
            'monroe@issue': bt.monroe.get(issue_dt),
            'wekiva@issue': bt.wekiva.get(issue_dt),
            'wekiva@trend': bt.wekiva.get(issue_dt - bt.TREND_LOOKBACK_STEPS * bt.STEP),
            'mayport@issue': bt.mayport_surge.get(issue_dt),
        }
        missing = [k2 for k2, v in checks.items() if v is None]
        print(f'  day {day} issue_dt={issue_dt}: missing={missing if missing else "none (future-window check needed)"}')
