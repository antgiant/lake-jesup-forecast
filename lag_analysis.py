import csv, datetime, statistics

data = {}
with open('jesup_harney_merged.csv', newline='') as f:
    r = csv.DictReader(f)
    for row in r:
        d = datetime.date.fromisoformat(row['date'])
        h = row['harney_gage_height_ft']
        if h == '':
            continue
        data[d] = (float(row['jesup_water_level_ft']), float(h))

dates = sorted(data)

def corr(xs, ys):
    n = len(xs)
    mx = sum(xs)/n; my = sum(ys)/n
    cov = sum((x-mx)*(y-my) for x,y in zip(xs,ys))/n
    sx = statistics.stdev(xs); sy = statistics.stdev(ys)
    return cov/(sx*sy)

print('Cross-correlation: jesup(t) vs harney(t - lag)')
best = None
for lag in range(-15, 16):
    xs, ys = [], []
    for d in dates:
        d2 = d - datetime.timedelta(days=lag)
        if d2 in data:
            xs.append(data[d][0])
            ys.append(data[d2][1])
    if len(xs) < 100:
        continue
    c = corr(xs, ys)
    marker = ''
    if best is None or c > best[1]:
        best = (lag, c)
    print(f'  lag={lag:+3d} days  n={len(xs):5d}  r={c:.4f}')

print()
print('Best lag:', best)
