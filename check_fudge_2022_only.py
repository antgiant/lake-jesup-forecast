"""Decisive, honest test: production baked coefficients exclude ALL of 2022 from training (see
bake_personal2_coefficients.py), so 2022 - which contains Ian and Nicole, the only 2 of the 5
named storms not otherwise in-sample for the production model - is genuinely held-out for this
model. Restricting the full big-delta (>=0.5ft) population to just 2022 removes the "production
model saw Fay/Irma/Milton during training" confound and asks the real question cleanly: for
honestly out-of-sample storm-adjacent big deltas, does the fudge help or hurt?
"""
import json

d = json.load(open('height_delta_grading.json'))
results = [r for r in d['results'] if r['date'][:4] == '2022']
FUDGE = 1.449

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

print(f'{"bucket":<14}{"n":>6}{"RMSE raw":>10}{"RMSE fudge":>12}{"mean|miss| raw":>16}{"mean|miss| fudge":>18}{"med% raw":>10}{"med% fudge":>11}')
bins = [(0.0,0.5),(0.5,1.0),(1.0,2.0),(2.0,100)]
for lo, hi in bins:
    rows = [r for r in results if lo <= abs(r['actual_delta']) < hi]
    if not rows: continue
    rmse_r, ma_r, mp_r, n = summarize(rows, 1.0)
    rmse_f, ma_f, mp_f, _ = summarize(rows, FUDGE)
    label = f'{lo:.1f}-{hi:.1f}' if hi<100 else f'{lo:.1f}+'
    print(f'{label:<14}{n:>6}{rmse_r:>10.3f}{rmse_f:>12.3f}{ma_r:>16.3f}{ma_f:>18.3f}{mp_r:>+10.1f}{mp_f:>+11.1f}')

big = [r for r in results if abs(r['actual_delta']) >= 0.5]
rmse_r, ma_r, mp_r, n = summarize(big, 1.0)
rmse_f, ma_f, mp_f, _ = summarize(big, FUDGE)
print(f'{"ALL >=0.5ft":<14}{n:>6}{rmse_r:>10.3f}{rmse_f:>12.3f}{ma_r:>16.3f}{ma_f:>18.3f}{mp_r:>+10.1f}{mp_f:>+11.1f}')

all_rows = results
rmse_r, ma_r, mp_r, n = summarize(all_rows, 1.0)
rmse_f, ma_f, mp_f, _ = summarize(all_rows, FUDGE)
print(f'{"ALL 2022":<14}{n:>6}{rmse_r:>10.3f}{rmse_f:>12.3f}{ma_r:>16.3f}{ma_f:>18.3f}{mp_r:>+10.1f}{mp_f:>+11.1f}')
