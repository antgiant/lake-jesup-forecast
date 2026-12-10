"""Why does a trailing-Harney-duration feature help 2026/Ian but hurt Fay? Pull the actual
Harney/Monroe daily trajectories for each event's final ~3 weeks to see the real physical shape -
is Harney already flat/elevated while Monroe keeps climbing (2026's pattern), or something
different for Fay?
"""
import datetime
import backtest_personal2 as bt

EVENTS = [
    ('TS Fay', datetime.date(2008, 9, 3), 21),
    ('Ian', datetime.date(2022, 10, 8), 21),
    ('2026 event', datetime.date(2026, 11, 30), 21),
]

for label, peak_date, days_back in EVENTS:
    print(f'--- {label} (peak {peak_date}) ---')
    start = peak_date - datetime.timedelta(days=days_back)
    d = start
    prev_h, prev_m = None, None
    while d <= peak_date:
        dt = datetime.datetime.combine(d, datetime.time(12))
        h, m = bt.harney.get(dt), bt.monroe.get(dt)
        if h is not None and m is not None:
            dh = f'{h-prev_h:+.2f}' if prev_h is not None else '    '
            dm = f'{m-prev_m:+.2f}' if prev_m is not None else '    '
            print(f'  {d}  harney={h:6.2f} ({dh})   monroe={m:6.2f} ({dm})')
            prev_h, prev_m = h, m
        d += datetime.timedelta(days=1)
    print()
