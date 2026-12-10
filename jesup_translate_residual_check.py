"""Cheap diagnostic, no new model fit: does the SAME-DAY Harney+Monroe -> Jesup translation
formula (JB0,JBH,JBM,JBI - used throughout this project, including every test above) show a
systematic bias at high water specifically? If Jesup's outlet structure genuinely behaves
differently once the lake/marsh floods (the "basin shape changes" hypothesis, applied to the
translation step rather than the rain-response step), residuals should trend with level, not
scatter randomly.
"""
import csv, datetime

def load_dv_simple(path, col_idx=3):
    out = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or not line.strip(): continue
            parts = line.rstrip('\n').split('\t')
            if parts[0] == 'agency_cd' or parts[1] == '15s': continue
            date, val = parts[2], parts[col_idx]
            if val == '': continue
            try: out[datetime.date.fromisoformat(date)] = float(val)
            except ValueError: pass
    return out

jesup, harney = {}, {}
with open('jesup_harney_merged.csv', newline='') as f:
    for row in csv.DictReader(f):
        d = datetime.date.fromisoformat(row['date'])
        jesup[d] = float(row['jesup_water_level_ft'])
        if row['harney_gage_height_ft']:
            harney[d] = float(row['harney_gage_height_ft'])
monroe = load_dv_simple('monroe_dv.rdb')

JB0, JBH, JBM, JBI = (-0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)
def jesup_translate(h, m):
    return JB0 + JBH*h + JBM*m + JBI*h*m

rows = []
for d, j in jesup.items():
    h, m = harney.get(d), monroe.get(d)
    if h is None or m is None: continue
    pred = jesup_translate(h, m)
    rows.append((d, h, m, j, j - pred))

print(f'n={len(rows)} same-day translation residuals')
rows.sort(key=lambda r: r[1])  # sort by Harney level
nbins = 10
bin_size = len(rows) // nbins
print(f'{"Harney range":<22}{"n":>6}{"mean resid":>12}{"resid std":>11}{"max |resid|":>13}')
for i in range(nbins):
    chunk = rows[i*bin_size: (i+1)*bin_size] if i < nbins-1 else rows[i*bin_size:]
    if not chunk: continue
    hs = [r[1] for r in chunk]
    resids = [r[4] for r in chunk]
    mean_r = sum(resids)/len(resids)
    std_r = (sum((r-mean_r)**2 for r in resids)/len(resids))**0.5
    max_abs = max(abs(r) for r in resids)
    print(f'{hs[0]:>6.2f} - {hs[-1]:<13.2f}{len(chunk):>6}{mean_r:>12.4f}{std_r:>11.4f}{max_abs:>13.4f}')

print()
print('Top 10 single-day worst residuals (|actual - translated|), with date/level context:')
worst = sorted(rows, key=lambda r: -abs(r[4]))[:10]
for d, h, m, j, resid in worst:
    print(f'  {d}  Harney={h:.2f}  Monroe={m:.2f}  Jesup actual={j:.2f}  resid={resid:+.2f}')
