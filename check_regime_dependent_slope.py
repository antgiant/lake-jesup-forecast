"""Does the relationship between 'trailing Harney elevation' and Monroe's subsequent rise
actually DIFFER depending on the absolute water level regime? Fay topped out ~11ft Harney (a
fairly ordinary historical level); 2026 topped out ~13.2ft (record territory). If a single linear
coefficient, fit across the WHOLE historical range, is too aggressive for low-level events like
Fay and too timid for record-high ones like 2026, that directly confirms scale-dependency rather
than a universal relationship - exactly matching this project's own earlier-established finding
that this basin's stage-storage geometry is genuinely nonlinear.
"""
import backtest_personal2 as bt

K = 16  # 4 days - representative mid-horizon

def trailing_mean_harney(dt, steps=28):
    vals = [bt.harney.get(dt - i * bt.STEP) for i in range(steps)]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None

LOW_THRESHOLD = 8.0
HIGH_THRESHOLD = 11.0

low_rows, mid_rows, high_rows = [], [], []
for dt in bt.all_dates:
    h_now = bt.harney.get(dt)
    if h_now is None: continue
    h_trail = trailing_mean_harney(dt)
    m_future = bt.monroe.get(dt + K * bt.STEP)
    m_now = bt.monroe.get(dt)
    if h_trail is None or m_future is None or m_now is None: continue
    rise = m_future - m_now
    row = (h_trail, rise)
    if h_now < LOW_THRESHOLD:
        low_rows.append(row)
    elif h_now > HIGH_THRESHOLD:
        high_rows.append(row)
    else:
        mid_rows.append(row)

def simple_slope(rows):
    n = len(rows)
    mean_x = sum(r[0] for r in rows) / n
    mean_y = sum(r[1] for r in rows) / n
    cov = sum((r[0]-mean_x)*(r[1]-mean_y) for r in rows) / n
    var_x = sum((r[0]-mean_x)**2 for r in rows) / n
    return cov / var_x if var_x > 0 else float('nan'), mean_x, mean_y, n

for label, rows in [('LOW (harney<8, Fay-like)', low_rows), ('MID (8-11)', mid_rows), ('HIGH (harney>11, 2026/Ian-like)', high_rows)]:
    slope, mean_x, mean_y, n = simple_slope(rows)
    print(f'{label}: n={n}  mean_trailing_harney={mean_x:.2f}  mean_future_monroe_rise={mean_y:+.3f}ft  slope(rise per ft of trailing harney)={slope:+.4f}')
