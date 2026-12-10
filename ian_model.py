import csv, datetime, statistics, json

data = {}
with open('jesup_harney_merged.csv', newline='') as f:
    r = csv.DictReader(f)
    for row in r:
        d = datetime.date.fromisoformat(row['date'])
        h = row['harney_gage_height_ft']
        if h == '':
            continue
        data[d] = (float(row['jesup_water_level_ft']), float(h))

LAG = 1
dates = sorted(data)
pairs = []
for d in dates:
    d2 = d - datetime.timedelta(days=LAG)
    if d2 in data:
        pairs.append((d, data[d][0], data[d2][1]))

train = [(d, j, h) for d, j, h in pairs if d.year != 2022]
test2022 = [(d, j, h) for d, j, h in pairs if d.year == 2022]

print('train n=', len(train), 'test2022 n=', len(test2022))

hs = [h for _, _, h in train]
js = [j for _, j, _ in train]
n = len(train)
mh = sum(hs)/n; mj = sum(js)/n
cov = sum((h-mh)*(j-mj) for h,j in zip(hs,js))/n
var_h = sum((h-mh)**2 for h in hs)/n
slope = cov/var_h
intercept = mj - slope*mh
print(f'Model: jesup = {slope:.4f} * harney(t-{LAG}) + {intercept:.4f}')

ss_res_train = sum((j - (slope*h+intercept))**2 for _,j,h in train)
ss_tot_train = sum((j-mj)**2 for _,j,h in train)
r2_train = 1 - ss_res_train/ss_tot_train
rmse_train = (ss_res_train/n)**0.5
print(f'Train: R2={r2_train:.4f} RMSE={rmse_train:.3f} ft (n={n})')

def eval_set(rows):
    if not rows: return None
    resid = [j-(slope*h+intercept) for _,j,h in rows]
    rmse = (sum(r**2 for r in resid)/len(resid))**0.5
    mae = sum(abs(r) for r in resid)/len(resid)
    j_mean = sum(j for _,j,_ in rows)/len(rows)
    ss_tot = sum((j-j_mean)**2 for _,j,_ in rows)
    ss_res = sum(r**2 for r in resid)
    r2 = 1 - ss_res/ss_tot if ss_tot > 0 else float('nan')
    return {'n': len(rows), 'rmse': rmse, 'mae': mae, 'r2': r2,
            'max_abs_err': max(abs(r) for r in resid),
            'max_err_date': rows[resid.index(max(resid,key=abs))][0].isoformat()}

full2022 = eval_set(test2022)
print('2022 full year:', full2022)

ian_start = datetime.date(2022,9,20)
ian_end = datetime.date(2022,12,31)
ian_rows = [(d,j,h) for d,j,h in test2022 if ian_start <= d <= ian_end]
normal_rows = [(d,j,h) for d,j,h in test2022 if not (ian_start <= d <= ian_end)]

ian_eval = eval_set(ian_rows)
normal_eval = eval_set(normal_rows)
print('Ian window (Sep20-Dec31 2022):', ian_eval)
print('Rest of 2022:', normal_eval)

# also check other years' storm-free RMSE for context, and rank all years by test RMSE if we retrain leave-one-year-out is expensive; instead just compute in-sample residuals per year using the same (2022-excluded) model, to see where 2022 ranks
by_year_resid = {}
for d,j,h in pairs:
    pred = slope*h+intercept
    by_year_resid.setdefault(d.year, []).append(j-pred)

print()
print('Yearly RMSE using the (2022-excluded) model, for context:')
yearly_out = []
for y in sorted(by_year_resid):
    resid = by_year_resid[y]
    rmse = (sum(r**2 for r in resid)/len(resid))**0.5
    yearly_out.append((y, len(resid), rmse))
    print(f'  {y}: n={len(resid):4d} rmse={rmse:.3f}')

# daily series for plotting: date, actual jesup, predicted jesup, harney(t-1), residual -- only 2021-01-01 onward for a readable chart, full span for context chart
plot_rows = []
for d,j,h in pairs:
    if d >= datetime.date(2019,1,1):
        pred = slope*h+intercept
        plot_rows.append({'date': d.isoformat(), 'actual': round(j,3), 'pred': round(pred,3), 'resid': round(j-pred,3)})

out = {
    'lag_days': LAG, 'slope': round(slope,4), 'intercept': round(intercept,4),
    'train_r2': round(r2_train,4), 'train_rmse': round(rmse_train,4), 'train_n': n,
    'full2022': full2022, 'ian_window': ian_eval, 'rest_2022': normal_eval,
    'yearly': [{'year':y,'n':nn,'rmse':round(rr,4)} for y,nn,rr in yearly_out],
    'series': plot_rows,
    'ian_start': ian_start.isoformat(), 'ian_end': ian_end.isoformat(),
}
with open('ian_model_data.json','w') as f:
    json.dump(out, f)
print()
print('wrote ian_model_data.json, series points:', len(plot_rows))
