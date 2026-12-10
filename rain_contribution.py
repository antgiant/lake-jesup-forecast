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

def load_dv_two(path):
    q, gh = {}, {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            if line.startswith('#') or not line.strip():
                continue
            parts = line.rstrip('\n').split('\t')
            if parts[0] == 'agency_cd' or parts[1] == '15s':
                continue
            if len(parts) < 6:
                continue
            date = parts[2]
            qv, ghv = parts[3], parts[5]
            d = datetime.date.fromisoformat(date)
            if qv != '': q[d] = float(qv)
            if ghv != '': gh[d] = float(ghv)
    return q, gh

jesup, harney = {}, {}
with open('jesup_harney_merged.csv', newline='') as f:
    r = csv.DictReader(f)
    for row in r:
        d = datetime.date.fromisoformat(row['date'])
        jesup[d] = float(row['jesup_water_level_ft'])
        if row['harney_gage_height_ft']:
            harney[d] = float(row['harney_gage_height_ft'])

monroe = load_dv_simple('monroe_dv.rdb')
econ_q, _ = load_dv_two('trib_econ_dv.rdb')
howell_q, _ = load_dv_two('trib_howell_dv.rdb')
gee_q, _ = load_dv_two('trib_gee_dv.rdb')

rain_raw = json.load(open('jesup_rainfall_daily.json'))
rain = {}
for t, p in zip(rain_raw['daily']['time'], rain_raw['daily']['precipitation_sum']):
    rain[datetime.date.fromisoformat(t)] = p / 25.4

def row_features(d):
    h = harney.get(d); h1 = harney.get(d - datetime.timedelta(days=1))
    m = monroe.get(d); m1 = monroe.get(d - datetime.timedelta(days=1))
    r0 = rain.get(d); r1 = rain.get(d - datetime.timedelta(days=1)); r2 = rain.get(d - datetime.timedelta(days=2))
    r3d = r0 + r1 + r2 if None not in (r0, r1, r2) else None
    r7vals = [rain.get(d - datetime.timedelta(days=k)) for k in range(7)]
    r7d = sum(r7vals) if all(v is not None for v in r7vals) else None
    return {'date': d, 'y': jesup.get(d), 'harney': h, 'monroe': m,
            'econ_q': econ_q.get(d), 'howell_q': howell_q.get(d), 'gee_q': gee_q.get(d),
            'rain0': r0, 'rain3d': r3d, 'rain7d': r7d}

rows = [row_features(d) for d in sorted(jesup)]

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

def fit_ols(rows, feat_keys, target_key='y'):
    X, Y = [], []
    for r in rows:
        if r[target_key] is None: continue
        xs = [r[k] for k in feat_keys]
        if any(x is None for x in xs): continue
        X.append(xs); Y.append(r[target_key])
    ncol = len(feat_keys) + 1
    ATA = [[0.0]*ncol for _ in range(ncol)]
    ATb = [0.0]*ncol
    for x, y in zip(X, Y):
        row = [1.0] + list(x)
        for i in range(ncol):
            ATb[i] += row[i]*y
            for j in range(ncol):
                ATA[i][j] += row[i]*row[j]
    return solve_linear(ATA, ATb)

def predict(beta, feat_keys, r):
    xs = [r[k] for k in feat_keys]
    return beta[0] + sum(b*x for b, x in zip(beta[1:], xs))

def eval_rows(beta, feat_keys, rows, target_key='y'):
    valid = [r for r in rows if r[target_key] is not None and all(r[k] is not None for k in feat_keys)]
    if not valid: return None
    resid = [r[target_key] - predict(beta, feat_keys, r) for r in valid]
    n = len(resid)
    rmse = (sum(e*e for e in resid)/n)**0.5
    ymean = sum(r[target_key] for r in valid)/n
    sstot = sum((r[target_key]-ymean)**2 for r in valid)
    ssres = sum(e*e for e in resid)
    r2 = 1 - ssres/sstot if sstot > 0 else float('nan')
    maxe_i = max(range(n), key=lambda i: abs(resid[i]))
    return {'n': n, 'rmse': rmse, 'r2': r2, 'max_abs_err': abs(resid[maxe_i]), 'max_err_date': valid[maxe_i]['date'].isoformat()}

ian_start, ian_end = datetime.date(2022,9,20), datetime.date(2022,12,31)

MODELS = {
    'harney_monroe':            ['harney','monroe'],
    'harney_monroe_rain':       ['harney','monroe','rain0','rain3d','rain7d'],
    'harney_monroe_tributaries':['harney','monroe','econ_q','howell_q','gee_q'],
    'harney_monroe_trib_rain':  ['harney','monroe','econ_q','howell_q','gee_q','rain0','rain3d','rain7d'],
}

for name, feats in MODELS.items():
    train_rows = [r for r in rows if r['date'].year != 2022]
    beta = fit_ols(train_rows, feats)
    train_eval = eval_rows(beta, feats, train_rows)
    test2022 = [r for r in rows if r['date'].year == 2022]
    ian_rows = [r for r in test2022 if ian_start <= r['date'] <= ian_end]
    rest_rows = [r for r in test2022 if not (ian_start <= r['date'] <= ian_end)]
    ian_eval = eval_rows(beta, feats, ian_rows)
    rest_eval = eval_rows(beta, feats, rest_rows)
    # miss on the actual Ian peak date specifically
    peak_row = max([r for r in ian_rows if r['y'] is not None], key=lambda r: r['y'])
    peak_pred = predict(beta, feats, peak_row) if all(peak_row[k] is not None for k in feats) else None
    print('===', name, feats, '===')
    print('  n_train:', train_eval['n'] if train_eval else 0)
    print('  train:', train_eval)
    print('  ian:', ian_eval)
    print('  rest2022:', rest_eval)
    if peak_pred is not None:
        print('  peak day ({}): actual={:.3f} pred={:.3f} miss={:.3f}'.format(peak_row['date'], peak_row['y'], peak_pred, peak_row['y']-peak_pred))
    print()
