"""At forecast time the model knows its own raw predicted_delta, not the true actual_delta - so a
deployable gate has to key off |predicted_delta|, not |actual_delta| (which is what
check_fudge_2022_only.py used). Tests whether gating on the observable quantity still captures
the same benefit, on the same honest out-of-sample 2022 data (includes Ian and Nicole)."""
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
    med_pct = pct_errs[len(pct_errs)//2] if pct_errs else float('nan')
    return rmse, mean_abs, med_pct, len(rows)

for gate in [0.0, 0.2, 0.3, 0.4, 0.5]:
    gated = [dict(r, predicted_delta=(FUDGE*r['predicted_delta'] if abs(r['predicted_delta']) >= gate else r['predicted_delta']))
             for r in results]
    rmse_r, ma_r, mp_r, n = summarize(results, 1.0)
    rmse_g, ma_g, mp_g, _ = summarize(gated, 1.0)  # already-fudged-where-gated values, fudge=1.0 no-op here
    n_gated = sum(1 for r in results if abs(r['predicted_delta']) >= gate)
    print(f'gate |pred_delta|>={gate:.1f}ft (n={n_gated}/{n} get fudged): '
          f'RMSE {rmse_r:.3f}->{rmse_g:.3f}   mean|miss| {ma_r:.3f}->{ma_g:.3f}   median% {mp_r:+.1f}->{mp_g:+.1f}')

print('\n--- for reference: gating on the (unobservable at forecast time) true |actual_delta| ---')
for gate in [0.0, 0.3, 0.5]:
    gated = [dict(r, predicted_delta=(FUDGE*r['predicted_delta'] if abs(r['actual_delta']) >= gate else r['predicted_delta']))
             for r in results]
    rmse_r, ma_r, mp_r, n = summarize(results, 1.0)
    rmse_g, ma_g, mp_g, _ = summarize(gated, 1.0)
    print(f'gate |actual_delta|>={gate:.1f}ft: RMSE {rmse_r:.3f}->{rmse_g:.3f}   mean|miss| {ma_r:.3f}->{ma_g:.3f}')
