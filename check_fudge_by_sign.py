"""Does the undershoot bias (and the right fudge factor) differ between rising deltas
(actual_delta>0) and falling deltas (actual_delta<0)? Fits separate FUDGE values per sign on
training data (all years except 2022, honest holdout) and tests both the combined and
sign-specific correction against the genuinely out-of-sample 2022 data (includes Ian and Nicole).
"""
import json, statistics

d = json.load(open('height_delta_grading.json'))
results = d['results']
train = [r for r in results if r['date'][:4] != '2022']
test = [r for r in results if r['date'][:4] == '2022']

def fit_fudge(rows):
    ratios = [r['predicted_delta'] / r['actual_delta'] for r in rows if abs(r['actual_delta']) >= 0.03]
    m = statistics.median(ratios)
    return 1.0 / m if m else 1.0

fudge_rise = fit_fudge([r for r in train if r['actual_delta'] > 0])
fudge_fall = fit_fudge([r for r in train if r['actual_delta'] < 0])
fudge_all = fit_fudge(train)
print(f'fitted FUDGE: rising deltas={fudge_rise:.3f}   falling deltas={fudge_fall:.3f}   combined (no sign split)={fudge_all:.3f}')

def summarize(rows, fudge_fn):
    ft_errs, pct_errs = [], []
    for r in rows:
        a, p = r['actual_delta'], r['predicted_delta']
        p_f = fudge_fn(r) * p
        ft_errs.append(p_f - a)
        if abs(a) >= 0.03:
            pct_errs.append((p_f - a) / a * 100)
    rmse = (sum(e*e for e in ft_errs)/len(ft_errs))**0.5
    mean_abs = sum(abs(e) for e in ft_errs)/len(ft_errs)
    pct_errs.sort(); n = len(pct_errs)
    med_pct = pct_errs[n//2] if n else float('nan')
    return rmse, mean_abs, med_pct, len(rows)

no_fudge = lambda r: 1.0
combined_fudge = lambda r: fudge_all
sign_fudge = lambda r: fudge_rise if r['actual_delta'] > 0 else fudge_fall

print(f'\n{"segment":<22}{"n":>6}{"RMSE raw":>10}{"RMSE combined":>15}{"RMSE sign-split":>17}'
      f'{"miss raw":>10}{"miss comb":>11}{"miss sign":>11}')
for label, pred in [('ALL 2022', test),
                     ('rising (actual>0)', [r for r in test if r['actual_delta']>0]),
                     ('falling (actual<0)', [r for r in test if r['actual_delta']<0]),
                     ('big rising (>=0.5ft)', [r for r in test if r['actual_delta']>=0.5]),
                     ('big falling (<=-0.5ft)', [r for r in test if r['actual_delta']<=-0.5])]:
    r0 = summarize(pred, no_fudge)
    r1 = summarize(pred, combined_fudge)
    r2 = summarize(pred, sign_fudge)
    print(f'{label:<22}{r0[3]:>6}{r0[0]:>10.3f}{r1[0]:>15.3f}{r2[0]:>17.3f}{r0[1]:>10.3f}{r1[1]:>11.3f}{r2[1]:>11.3f}')
