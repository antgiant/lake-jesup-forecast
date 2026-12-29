"""Long-range (beyond the Wooley model's 8 days) flood-stage EXIT timing: a daily Jesup level model rolled
forward with CLIMATOLOGICAL rain (historical rain for the same calendar window, years weighted by how
similar their trailing-30-day rain was to now), many sampled rain futures -> a distribution of exit dates.

Back-tested leave-one-flood-out on the 7 past floods by analysis/rollout_exit_backtest.py (same feature
set / model / rain sampling as here - keep the two in sync). Median error of the ensemble-median exit
date: ~1 d at <7 d out, ~2 d at 7-14 d, ~7 d at 14-30 d, ~7 d at 30-60 d; the 50% range caught the true
date ~50% of the time (well calibrated), the 90% range only ~75% (a bit narrow).
"""
import csv, datetime as dt, json, os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
HISTORY_CSV = os.path.join(HERE, 'jesup_harney_merged.csv')
RAIN_JSON = os.path.join(HERE, 'jesup_rainfall_daily.json')
MODEL_CACHE = os.path.join(HERE, '..', 'cache', 'flood_rollout_model.joblib')
HORIZON = 120
N_MEMBERS = 300
_state = {}

def feats(Lw, r_recent, doy_t):
    """Lw: last 4 daily levels (oldest..t); r_recent: rain for days t-20..t+1 (22 values, last = t+1)."""
    Lt = Lw[-1]
    d3 = (Lw[-1] - Lw[-4]) / 3.0; d1 = Lw[-1] - Lw[-2]
    r1 = r_recent[-1]; r0 = r_recent[-2]; r3 = r_recent[-5:-1].sum(); r7 = r_recent[-9:-1].sum(); r20 = r_recent[:-1].sum()
    return [Lt, d1, d3, r1, r0, r3, r7, r20, np.sin(2*np.pi*doy_t/365.25), np.cos(2*np.pi*doy_t/365.25)]

def _feats_batch(Lmem, rr, doy_t):
    """Vectorised feats() over all ensemble members (identical column order)."""
    Lt = Lmem[:, -1]
    ang = 2 * np.pi * doy_t / 365.25
    return np.column_stack([Lt, Lt - Lmem[:, -2], (Lmem[:, -1] - Lmem[:, -4]) / 3.0, rr[:, -1], rr[:, -2],
                            rr[:, -5:-1].sum(1), rr[:, -9:-1].sum(1), rr[:, :-1].sum(1),
                            np.full(len(Lt), np.sin(ang)), np.full(len(Lt), np.cos(ang))])

def _history():
    if 'hist' in _state:
        return _state['hist']
    lev = {}
    for r in csv.DictReader(open(HISTORY_CSV)):
        lev[dt.date.fromisoformat(r['date'])] = float(r['jesup_water_level_ft'])
    rj = json.load(open(RAIN_JSON))['daily']
    rain = {dt.date.fromisoformat(t): v / 25.4 for t, v in zip(rj['time'], rj['precipitation_sum'])}
    d0, d1 = min(lev), max(lev)
    days = [d0 + dt.timedelta(i) for i in range((d1 - d0).days + 1)]
    L = np.full(len(days), np.nan); R = np.zeros(len(days))
    for i, x in enumerate(days):
        if x in lev: L[i] = lev[x]
        R[i] = rain.get(x, 0.0)
    for i in range(len(L)):
        if np.isnan(L[i]):
            j = i
            while j < len(L) and np.isnan(L[j]): j += 1
            if i > 0 and j < len(L) and (j - i) <= 4:
                for k in range(i, j): L[k] = L[i-1] + (L[j] - L[i-1]) * (k - i + 1) / (j - i + 1)
    doy = np.array([x.timetuple().tm_yday for x in days])
    _state['hist'] = (days, L, R, doy)
    return _state['hist']

def _model():
    """Gradient-boosted one-step model trained on ALL history (cached on disk, keyed by the CSV's size+mtime)."""
    if 'model' in _state:
        return _state['model']
    import joblib
    from sklearn.ensemble import HistGradientBoostingRegressor
    key = (os.path.getsize(HISTORY_CSV), int(os.path.getmtime(HISTORY_CSV)))
    try:
        obj = joblib.load(MODEL_CACHE)
        if obj.get('key') == key:
            _state['model'] = obj['model']
            return obj['model']
    except Exception:
        pass
    days, L, R, doy = _history()
    X, y = [], []
    for t in range(21, len(days) - 1):
        Lw = L[t-3:t+1]
        if np.isnan(Lw).any() or np.isnan(L[t+1]) or L[t] < 4.0: continue
        X.append(feats(Lw, R[t-20:t+2], doy[t])); y.append(L[t+1] - L[t])
    mdl = HistGradientBoostingRegressor(max_iter=250, learning_rate=0.05, max_depth=4, min_samples_leaf=30,
                                        random_state=0).fit(np.array(X), np.array(y))
    os.makedirs(os.path.dirname(MODEL_CACHE), exist_ok=True)
    joblib.dump({'key': key, 'model': mdl}, MODEL_CACHE)
    _state['model'] = mdl
    return mdl

def exit_distribution(last4_levels, rain_t29_to_t, today, stage, seed=7):
    """last4_levels: daily-mean Jesup levels for days t-3..t (t = last complete day); rain_t29_to_t: daily rain
    (inches) for t-29..t (30 values); today: the date of t. Returns (quantile days [p5,p25,p50,p75,p95] from t
    until the level first drops below `stage` (inf if beyond HORIZON), fraction of members that exit within
    HORIZON)."""
    rng = np.random.default_rng(seed)
    mdl = _model()
    days, L, R, doy_hist = _history()
    rain30 = np.asarray(rain_t29_to_t, float)
    r30_now = float(rain30.sum())
    r30h = np.array([R[max(0, i-29):i+1].sum() for i in range(len(days))])  # historical trailing 30-day rain
    cand, w = [], []
    for yy in range(1996, today.year):
        try:
            ti = days.index(dt.date(yy, today.month, min(today.day, 28)))
        except ValueError:
            continue
        if ti + HORIZON + 12 >= len(days) or ti < 40: continue
        cand.append(ti); w.append(np.exp(-0.5 * ((r30h[ti] - r30_now) / 2.0) ** 2))
    w = np.array(w); w = w / w.sum()
    n = N_MEMBERS
    Lmem = np.tile(np.asarray(last4_levels, float), (n, 1))
    rain_hist = np.tile(rain30[-21:], (n, 1))
    pick = rng.choice(len(cand), size=n, p=w); off = rng.integers(-10, 11, size=n)
    fut = np.array([R[cand[p] + o + 1: cand[p] + o + 1 + HORIZON] for p, o in zip(pick, off)])
    exit_day = np.full(n, np.inf); alive = np.ones(n, bool)
    doy0 = today.timetuple().tm_yday
    for s in range(HORIZON):
        rr = np.concatenate([rain_hist[:, -21:], fut[:, s:s+1]], axis=1)
        F = _feats_batch(Lmem, rr, (doy0 + s) % 365 + 1)
        newL = Lmem[:, -1] + mdl.predict(F)
        crossed = alive & (newL < stage)
        exit_day[crossed] = s + 1; alive &= ~crossed
        Lmem = np.concatenate([Lmem[:, 1:], newL[:, None]], axis=1)
        rain_hist = np.concatenate([rain_hist, fut[:, s:s+1]], axis=1)
        if not alive.any(): break
    q = np.percentile(np.where(np.isinf(exit_day), 1e9, exit_day), [5, 25, 50, 75, 95])
    q = [float('inf') if x >= 1e9 else float(x) for x in q]
    return q, float(np.mean(np.isfinite(exit_day)))
