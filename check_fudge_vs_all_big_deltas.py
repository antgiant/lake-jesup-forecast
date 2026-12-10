"""The actually-correct test for 'does the fudge factor help or hurt big real changes': apply it
to every sample with |actual_delta|>=0.5ft in the full ~25,300-sample scan - all 213 independent
episodes' worth, not just the 15 that happen to overlap a named storm's narrow +/-10 day window.

Reuses height_delta_grading.json directly rather than re-fitting: since both predicted_level and
actual_level share the same issue_level baseline, the raw ft error is just
predicted_delta - actual_delta (issue_level cancels), no need to recompute from the model.
"""
import json, statistics

d = json.load(open('height_delta_grading.json'))
results = d['results']
FUDGE = 1.449  # the already-fitted global median-ratio fudge (fudge_factor_test.py, 2022-excluded training)

def summarize(rows, fudge):
    ft_errs, pct_errs = [], []
    for r in rows:
        a, p = r['actual_delta'], r['predicted_delta']
        p_f = fudge * p
        ft_errs.append(p_f - a)
        if abs(a) >= 0.03:
            pct_errs.append((p_f - a) / a * 100)
    rmse = (sum(e*e for e in ft_errs)/len(ft_errs))**0.5
    mean_abs = sum(abs(e) for e in ft_errs)/len(ft_errs)
    pct_errs.sort()
    med_pct = pct_errs[len(pct_errs)//2]
    return rmse, mean_abs, med_pct, len(rows)

bins = [(0.5,1.0),(1.0,2.0),(2.0,100)]
print(f'{"bucket":<12}{"n":>6}{"RMSE raw":>10}{"RMSE fudge":>12}{"mean|miss| raw":>16}{"mean|miss| fudge":>18}{"med% raw":>10}{"med% fudge":>11}')
all_rows = []
for lo, hi in bins:
    rows = [r for r in results if lo <= abs(r['actual_delta']) < hi]
    all_rows.extend(rows)
    rmse_r, ma_r, mp_r, n = summarize(rows, 1.0)
    rmse_f, ma_f, mp_f, _ = summarize(rows, FUDGE)
    label = f'{lo:.1f}-{hi:.1f}' if hi<100 else f'{lo:.1f}+'
    print(f'{label:<12}{n:>6}{rmse_r:>10.3f}{rmse_f:>12.3f}{ma_r:>16.3f}{ma_f:>18.3f}{mp_r:>+10.1f}{mp_f:>+11.1f}')

rmse_r, ma_r, mp_r, n = summarize(all_rows, 1.0)
rmse_f, ma_f, mp_f, _ = summarize(all_rows, FUDGE)
print(f'{"ALL >=0.5ft":<12}{n:>6}{rmse_r:>10.3f}{rmse_f:>12.3f}{ma_r:>16.3f}{ma_f:>18.3f}{mp_r:>+10.1f}{mp_f:>+11.1f}')

# split: episodes overlapping a named storm window vs not, using the same window def as before
import datetime
import backtest_personal2 as b2
storm_windows = []
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    storm_windows.append((peak_date - datetime.timedelta(days=win), peak_date + datetime.timedelta(days=win)))

def in_storm_window(date_iso):
    dt = datetime.datetime.fromisoformat(date_iso).date()
    return any(lo <= dt <= hi for lo, hi in storm_windows)

storm_rows = [r for r in all_rows if in_storm_window(r['date'])]
nonstorm_rows = [r for r in all_rows if not in_storm_window(r['date'])]
print(f'\nsplit by proximity to a named storm window:')
for tag, rows in [('near a named storm', storm_rows), ('NOT near a named storm', nonstorm_rows)]:
    rmse_r, ma_r, mp_r, n = summarize(rows, 1.0)
    rmse_f, ma_f, mp_f, _ = summarize(rows, FUDGE)
    print(f'  {tag:<24}n={n:<6} mean|miss| raw={ma_r:.3f}  fudged={ma_f:.3f}   median% raw={mp_r:+.1f}  fudged={mp_f:+.1f}')
