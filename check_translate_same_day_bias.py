"""If jesup_translate(harney_now, monroe_now) has a systematic bias on REAL same-day values (zero
forecast lead, no model involved at all), that would explain the +1.00 in signed bias found in
the K=4 "normal" bucket WITHOUT needing any new feature - because predict_jesup_personal2.py's
live personal2_forecast() anchors every forecast to a bias computed exactly this way:
    bias = last_jesup - p1.predict(harney_now, monroe_now)
applied uniformly to every k. backtest_personal2.py's own validation NEVER applies this
anchoring - if the raw translate is biased, backtest numbers overstate the live error.
"""
import csv, datetime
import backtest_personal2 as bt

rows = []
for d, j in bt.jesup_daily.items():
    dt = datetime.datetime.combine(d, datetime.time(0))
    h = bt.harney.get(dt)
    m = bt.monroe.get(dt)
    if h is None or m is None:
        continue
    pred = bt.jesup_translate(h, m)
    rows.append((d, j, pred, j - pred))

print(f'n={len(rows)} same-day (zero-lead) comparisons')
errs = [r[3] for r in rows]
mean_signed = sum(errs) / len(errs)
mean_abs = sum(abs(e) for e in errs) / len(errs)
print(f'mean SIGNED error: {mean_signed:+.4f} ft ({mean_signed*12:+.2f} in)')
print(f'mean ABS error: {mean_abs:.4f} ft ({mean_abs*12:.2f} in)')

# Check this specifically within 2022 (same window as the K=4 normal-bucket test)
rows_2022 = [r for r in rows if r[0].year == 2022]
errs_2022 = [r[3] for r in rows_2022]
if errs_2022:
    mean_signed_2022 = sum(errs_2022) / len(errs_2022)
    print(f'\nWithin 2022 only (n={len(rows_2022)}): mean SIGNED error = {mean_signed_2022:+.4f} ft'
          f' ({mean_signed_2022*12:+.2f} in)')

# Check trend over time - is the bias constant, or has it drifted (e.g. gauge datum changed)?
by_year = {}
for d, j, pred, e in rows:
    by_year.setdefault(d.year, []).append(e)
print('\nMean signed error by year:')
for yr in sorted(by_year):
    vals = by_year[yr]
    print(f'  {yr}: n={len(vals):<5} mean={sum(vals)/len(vals)*12:+.2f} in')
