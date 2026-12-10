"""The worst 1-day-ahead error found (20.7 in, 2022-09-28 00:00 UTC, Ian's onset) - diagnose the
mechanism. TREND_LOOKBACK_STEPS=4 (a full day) was deliberately chosen for the LONG-horizon model
to avoid noise amplification (see backtest_personal2.py's module comment) - but that choice is
applied UNIFORMLY to every k, including k=4 (1 day out). For a 1-day forecast specifically, a
full-day-old trend reading may already be stale by the time a sudden onset is underway - check
what the trend features actually looked like at this exact issue time.
"""
import datetime
import backtest_personal2 as bt

K = 4
dt = datetime.datetime(2022, 9, 28, 0, 0)
print(f'Issue time: {dt}')
for lookback_steps, label in [(1, '6h'), (2, '12h'), (4, '24h (current)'), (8, '48h')]:
    h_now = bt.harney.get(dt)
    h_back = bt.harney.get(dt - lookback_steps * bt.STEP)
    m_now = bt.monroe.get(dt)
    m_back = bt.monroe.get(dt - lookback_steps * bt.STEP)
    if h_now is not None and h_back is not None:
        print(f'  lookback={label:<14} harney trend={h_now - h_back:+.3f} ft/{lookback_steps*6}h   '
              f'monroe trend={(m_now - m_back) if m_now and m_back else None}')

print()
print('Harney/Monroe actual values around the onset, every step (6h):')
for i in range(-8, 9):
    t = dt + i * bt.STEP
    print(f'  {t}  harney={bt.harney.get(t)}  monroe={bt.monroe.get(t)}')

print()
print('Jesup daily actual around onset:')
for i in range(-2, 4):
    d = dt.date() + datetime.timedelta(days=i)
    print(f'  {d}  jesup={bt.jesup_daily.get(d)}')

print()
print('Basin/local rain (trailing+future) at issue time:')
excl = []  # no exclusion needed for a quick feature check
print('  trailing basin (14d):', bt.trailing_sum(bt.basin, dt))
print('  future basin (1d, capped at QPF horizon):', bt.future_sum(bt.basin, dt, min(K, bt.QPF_HORIZON_STEPS)))
print('  trailing local (14d):', bt.trailing_sum(bt.local, dt))
print('  future local (1d):', bt.future_sum(bt.local, dt, min(K, bt.QPF_HORIZON_STEPS)))
print('  late-window basin (1d):', bt.late_window_rain(bt.basin, dt, K))
print('  late-window local (1d):', bt.late_window_rain(bt.local, dt, K))
print('  surge now:', bt.mayport_surge.get(dt))
