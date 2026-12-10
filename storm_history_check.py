import csv, datetime, json

def load_dv_simple(path, col_idx=3):
    out = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or not line.strip():
                continue
            parts = line.rstrip('\n').split('\t')
            if parts[0] == 'agency_cd' or parts[1] == '15s':
                continue
            date, val = parts[2], parts[col_idx]
            if val == '':
                continue
            out[datetime.date.fromisoformat(date)] = float(val)
    return out

jesup, harney = {}, {}
with open('jesup_harney_merged.csv', newline='') as f:
    r = csv.DictReader(f)
    for row in r:
        d = datetime.date.fromisoformat(row['date'])
        jesup[d] = float(row['jesup_water_level_ft'])
        if row['harney_gage_height_ft']:
            harney[d] = float(row['harney_gage_height_ft'])
monroe = load_dv_simple('monroe_dv.rdb')

def solve_linear(A, b):
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        if abs(pv) < 1e-12: continue
        for j in range(col, n+1): M[col][j] /= pv
        for r2 in range(n):
            if r2 != col:
                factor = M[r2][col]
                for j in range(col, n+1): M[r2][j] -= factor*M[col][j]
    return [M[i][n] for i in range(n)]

all_dates = sorted(jesup)

def fit_excluding_year(exclude_year):
    X, Y = [], []
    for d in all_dates:
        if d.year == exclude_year:
            continue
        h, m = harney.get(d), monroe.get(d)
        if h is None or m is None:
            continue
        X.append((1.0, h, m))
        Y.append(jesup[d])
    ncol = 3
    ATA = [[0.0]*ncol for _ in range(ncol)]
    ATb = [0.0]*ncol
    for row, y in zip(X, Y):
        for i in range(ncol):
            ATb[i] += row[i]*y
            for j in range(ncol):
                ATA[i][j] += row[i]*row[j]
    return solve_linear(ATA, ATb)

def pred_with_beta(beta, d):
    h, m = harney.get(d), monroe.get(d)
    if h is None or m is None:
        return None
    b0, bh, bm = beta
    return b0 + bh*h + bm*m

# NWS LKJF1 historic crest list (approximate dates); find actual local peak in OUR
# SJRWMD series within +/- 10 days of each, then compare to model prediction that day.
events = [
    ('1998-03-10', 'Winter/El Nino flooding', 10),
    ('1999-11-02', 'Irene (1999) aftermath', 10),
    ('2002-09-06', 'Sept. 2002 system', 10),
    ('2008-09-01', 'Tropical Storm Fay', 10),
    ('2017-09-23', 'Hurricane Irma', 10),
    ('2022-10-07', 'Hurricane Ian', 10),
    ('2022-11-10', 'Hurricane Nicole', 4),   # tight window: Ian's recession was still elevated through late Oct
    ('2024-10-19', 'Hurricane Milton', 10),
]

print(f'{"Event":<28}{"Anchor date":<13}{"Actual peak":>12}{"Peak date":>12}{"Predicted":>11}{"Miss (ft)":>11}')
results = []
for date_str, label, win_days in events:
    anchor = datetime.date.fromisoformat(date_str)
    window = [d for d in jesup if abs((d - anchor).days) <= win_days]
    if not window:
        print(f'{label:<28}{date_str:<13}  no data in window')
        continue
    peak_date = max(window, key=lambda d: jesup[d])
    actual_peak = jesup[peak_date]
    beta = fit_excluding_year(peak_date.year)
    predicted = pred_with_beta(beta, peak_date)
    if predicted is None:
        print(f'{label:<28}{date_str:<13}{actual_peak:>12.2f}{peak_date.isoformat():>12}  (no harney/monroe data)')
        continue
    miss = actual_peak - predicted
    results.append({'label': label, 'anchor': date_str, 'peak_date': peak_date.isoformat(),
                     'actual': round(actual_peak,3), 'pred': round(predicted,3), 'miss': round(miss,3)})
    print(f'{label:<28}{date_str:<13}{actual_peak:>12.2f}{peak_date.isoformat():>12}{predicted:>11.2f}{miss:>+11.2f}')

print()
misses = [abs(r['miss']) for r in results]
print('Mean absolute miss across events:', round(sum(misses)/len(misses), 3), 'ft')
print('Worst miss:', max(results, key=lambda r: abs(r['miss'])))
print('Best miss:', min(results, key=lambda r: abs(r['miss'])))

json.dump(results, open('storm_history_results.json','w'))
