import csv, datetime, json, statistics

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
    q = {}
    gh = {}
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
            qv, qcd, ghv, ghcd = parts[3], parts[4], parts[5], parts[6] if len(parts) > 6 else ''
            d = datetime.date.fromisoformat(date)
            if qv != '':
                q[d] = float(qv)
            if ghv != '':
                gh[d] = float(ghv)
    return q, gh

jesup = {}
harney = {}
with open('jesup_harney_merged.csv', newline='') as f:
    r = csv.DictReader(f)
    for row in r:
        d = datetime.date.fromisoformat(row['date'])
        jesup[d] = float(row['jesup_water_level_ft'])
        if row['harney_gage_height_ft']:
            harney[d] = float(row['harney_gage_height_ft'])

monroe = load_dv_simple('monroe_dv.rdb')
econ_q, econ_gh = load_dv_two('trib_econ_dv.rdb')
howell_q, howell_gh = load_dv_two('trib_howell_dv.rdb')
gee_q, gee_gh = load_dv_two('trib_gee_dv.rdb')

rain_raw = json.load(open('jesup_rainfall_daily.json'))
rain = {}
for t, p in zip(rain_raw['daily']['time'], rain_raw['daily']['precipitation_sum']):
    rain[datetime.date.fromisoformat(t)] = p / 25.4  # inches

all_dates = sorted(jesup)

def get_series(d, offset_days=0):
    dd = d - datetime.timedelta(days=offset_days)
    return dd

def row_features(d):
    y = jesup.get(d)
    h = harney.get(d)
    h1 = harney.get(d - datetime.timedelta(days=1))
    m = monroe.get(d)
    m1 = monroe.get(d - datetime.timedelta(days=1))
    eq = econ_q.get(d)
    hq = howell_q.get(d)
    gq = gee_q.get(d)
    r0 = rain.get(d)
    r1 = rain.get(d - datetime.timedelta(days=1))
    r2 = rain.get(d - datetime.timedelta(days=2))
    r3d = None
    if r0 is not None and r1 is not None and r2 is not None:
        r3d = r0 + r1 + r2
    r7d = None
    r7vals = [rain.get(d - datetime.timedelta(days=k)) for k in range(7)]
    if all(v is not None for v in r7vals):
        r7d = sum(r7vals)
    hv = (h - h1) if (h is not None and h1 is not None) else None
    mv = (m - m1) if (m is not None and m1 is not None) else None
    return {'date': d, 'y': y, 'harney': h, 'harney_v': hv, 'monroe': m, 'monroe_v': mv,
            'econ_q': eq, 'howell_q': hq, 'gee_q': gq, 'rain0': r0, 'rain3d': r3d, 'rain7d': r7d}

rows = [row_features(d) for d in all_dates]

def fit_ols(rows, feat_keys, target_key='y'):
    X = []
    Y = []
    kept = []
    for r in rows:
        if r[target_key] is None:
            continue
        xs = [r[k] for k in feat_keys]
        if any(x is None for x in xs):
            continue
        X.append(xs)
        Y.append(r[target_key])
        kept.append(r)
    n = len(X)
    p = len(feat_keys)
    # normal equations with intercept
    import copy
    XT = [[1.0] + list(x) for x in X]
    ncol = p + 1
    ATA = [[0.0]*ncol for _ in range(ncol)]
    ATb = [0.0]*ncol
    for row, y in zip(XT, Y):
        for i in range(ncol):
            ATb[i] += row[i]*y
            for j in range(ncol):
                ATA[i][j] += row[i]*row[j]
    beta = solve_linear(ATA, ATb)
    return beta, kept

def solve_linear(A, b):
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        M[col], M[piv] = M[piv], M[col]
        pivval = M[col][col]
        if abs(pivval) < 1e-12:
            continue
        for j in range(col, n+1):
            M[col][j] /= pivval
        for r2 in range(n):
            if r2 != col:
                factor = M[r2][col]
                for j in range(col, n+1):
                    M[r2][j] -= factor * M[col][j]
    return [M[i][n] for i in range(n)]

def predict(beta, feat_keys, r):
    xs = [r[k] for k in feat_keys]
    return beta[0] + sum(b*x for b, x in zip(beta[1:], xs))

def eval_rows(beta, feat_keys, rows, target_key='y'):
    valid = [r for r in rows if r[target_key] is not None and all(r[k] is not None for k in feat_keys)]
    if not valid:
        return None
    resid = [r[target_key] - predict(beta, feat_keys, r) for r in valid]
    n = len(resid)
    rmse = (sum(e*e for e in resid)/n)**0.5
    mae = sum(abs(e) for e in resid)/n
    ymean = sum(r[target_key] for r in valid)/n
    sstot = sum((r[target_key]-ymean)**2 for r in valid)
    ssres = sum(e*e for e in resid)
    r2 = 1 - ssres/sstot if sstot > 0 else float('nan')
    maxe = max(resid, key=abs)
    maxe_i = resid.index(maxe)
    return {'n': n, 'rmse': rmse, 'mae': mae, 'r2': r2, 'max_abs_err': abs(maxe),
            'max_err_date': valid[maxe_i]['date'].isoformat()}

MODELS = {
    'harney_only': ['harney'],
    'harney_velocity': ['harney', 'harney_v'],
    'harney_monroe': ['harney', 'monroe'],
    'harney_monroe_velocity': ['harney', 'harney_v', 'monroe', 'monroe_v'],
    'full_tributaries_rain': ['harney', 'monroe', 'econ_q', 'howell_q', 'gee_q', 'rain0', 'rain3d', 'rain7d'],
}

ian_start = datetime.date(2022, 9, 20)
ian_end = datetime.date(2022, 12, 31)

results = {}
for name, feats in MODELS.items():
    train_rows = [r for r in rows if r['date'].year != 2022]
    beta, kept = fit_ols(train_rows, feats)
    train_eval = eval_rows(beta, feats, train_rows)
    test2022 = [r for r in rows if r['date'].year == 2022]
    full2022 = eval_rows(beta, feats, test2022)
    ian_rows = [r for r in test2022 if ian_start <= r['date'] <= ian_end]
    rest_rows = [r for r in test2022 if not (ian_start <= r['date'] <= ian_end)]
    ian_eval = eval_rows(beta, feats, ian_rows)
    rest_eval = eval_rows(beta, feats, rest_rows)
    results[name] = {
        'features': feats, 'beta': beta, 'train_n': train_eval['n'] if train_eval else 0,
        'train': train_eval, 'full2022': full2022, 'ian': ian_eval, 'rest2022': rest_eval,
    }
    print('=== {} ({}) ==='.format(name, feats))
    print('  train:', train_eval)
    print('  full2022:', full2022)
    print('  ian:', ian_eval)
    print('  rest2022:', rest_eval)
    print()

with open('model_comparison.json', 'w') as f:
    json.dump(results, f, indent=2, default=str)
print('wrote model_comparison.json')
print()
print('feature availability (non-null count) over full date range:')
for k in ['harney','harney_v','monroe','monroe_v','econ_q','howell_q','gee_q','rain0','rain3d','rain7d']:
    cnt = sum(1 for r in rows if r[k] is not None)
    print(f'  {k}: {cnt} / {len(rows)}')
