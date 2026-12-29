"""Leave-one-flood-out backtest of a ROLLOUT exit-timing model for Lake Jesup flood stage.

Idea (user's): beyond the Wooley model's 8-day horizon there is no rain forecast, so roll a daily level
model forward using *climatological* rain - historical rainfall for the same calendar window, with years
weighted by how similar their recent (trailing-30-day) rain was to now. Many sampled rain futures give a
distribution of exit dates, which can be scored against the 7 real past floods.

Model: one-step daily level change  dL(t+1) = f(L_t, recent trend, rain t+1, trailing rain, season)
fit by gradient boosting on 1996-2026 days with L >= 4 ft, excluding the held-out flood's years.
Run:  python rollout_exit_backtest.py [STAGE_FT] [N_MEMBERS]
"""
import csv, datetime as dt, json, os, sys
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

STAGE = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
NMEM = int(sys.argv[2]) if len(sys.argv) > 2 else 150
HORIZON = 120
HERE = os.path.dirname(os.path.abspath(__file__))
FC = os.path.join(HERE, '..')
rng = np.random.default_rng(7)

# ---- data (daily) ----
lev = {}
for r in csv.DictReader(open(os.path.join(FC, 'jesup_harney_merged.csv'))):
    lev[dt.date.fromisoformat(r['date'])] = float(r['jesup_water_level_ft'])
rj = json.load(open(os.path.join(FC, 'jesup_rainfall_daily.json')))['daily']
rain = {dt.date.fromisoformat(t): (v / 25.4) for t, v in zip(rj['time'], rj['precipitation_sum'])}
d0, d1 = min(lev), max(lev)
days = [d0 + dt.timedelta(i) for i in range((d1 - d0).days + 1)]
L = np.full(len(days), np.nan); R = np.zeros(len(days))
for i, x in enumerate(days):
    if x in lev: L[i] = lev[x]
    R[i] = rain.get(x, 0.0)
# interpolate gaps <= 4 days
for i in range(len(L)):
    if np.isnan(L[i]):
        j = i
        while j < len(L) and np.isnan(L[j]): j += 1
        if i > 0 and j < len(L) and (j - i) <= 4:
            for k in range(i, j): L[k] = L[i-1] + (L[j] - L[i-1]) * (k - i + 1) / (j - i + 1)
doy = np.array([x.timetuple().tm_yday for x in days]); year = np.array([x.year for x in days])

def feats(Lw, r_recent, doy_t):
    """Lw: last 4 levels ending at t (oldest..t); r_recent: rain days t-20..t+1 (22 values, last = t+1)."""
    Lt = Lw[-1]
    d3 = (Lw[-1] - Lw[-4]) / 3.0; d1 = Lw[-1] - Lw[-2]
    r1 = r_recent[-1]; r0 = r_recent[-2]; r3 = r_recent[-5:-1].sum(); r7 = r_recent[-9:-1].sum(); r20 = r_recent[:-1].sum()
    return [Lt, d1, d3, r1, r0, r3, r7, r20, np.sin(2*np.pi*doy_t/365.25), np.cos(2*np.pi*doy_t/365.25)]

# training table
X, y, yr_of = [], [], []
for t in range(21, len(days) - 1):
    Lw = L[t-3:t+1]
    if np.isnan(Lw).any() or np.isnan(L[t+1]) or L[t] < 4.0: continue
    X.append(feats(Lw, R[t-20:t+2], doy[t])); y.append(L[t+1] - L[t]); yr_of.append(year[t])
X, y, yr_of = np.array(X), np.array(y), np.array(yr_of)
print(f'training rows (L>=4 ft): {len(y)}')

# flood episodes at STAGE (crest >= STAGE+0.5), falling-limb days with true days-to-exit
eps, cur = [], None
for i, x in enumerate(days):
    if not np.isnan(L[i]) and L[i] >= STAGE:
        cur = cur or [i, i]; cur[1] = i
    elif cur: eps.append(cur); cur = None
episodes = []
for a, b in eps:
    if np.nanmax(L[a:b+1]) < STAGE + 0.5: continue
    crest = a + int(np.nanargmax(L[a:b+1]))
    episodes.append((a, b, crest))
print('episodes:', [(str(days[a]), f'crest {np.nanmax(L[a:b+1]):.2f}') for a, b, c in episodes])

def fit(exclude_years):
    m = ~np.isin(yr_of, exclude_years)
    mdl = HistGradientBoostingRegressor(max_iter=250, learning_rate=0.05, max_depth=4, min_samples_leaf=30, random_state=0)
    return mdl.fit(X[m], y[m])

def rollout(mdl, t, exclude_years, weighted=True, deterministic_mean=False):
    """Members' exit-day arrays from issue index t. Rain futures: other years, same calendar window +-10 d,
    year weights from similarity of trailing-30-day rain."""
    r30_now = R[t-29:t+1].sum()
    cand = [yy for yy in range(1996, 2026) if yy not in exclude_years]
    # trailing-30d rain of each candidate year at the same calendar day
    w, starts = [], []
    for yy in cand:
        try:
            ti = days.index(dt.date(yy, days[t].month, min(days[t].day, 28)))
        except ValueError:
            continue
        if ti + HORIZON + 12 >= len(days) or ti < 40: continue
        r30 = R[ti-29:ti+1].sum()
        w.append(np.exp(-0.5 * ((r30 - r30_now) / 2.0) ** 2) if weighted else 1.0); starts.append(ti)
    w = np.array(w); w = w / w.sum()
    n = 1 if deterministic_mean else NMEM
    Lmem = np.tile(L[t-3:t+1], (n, 1))
    rain_hist = np.tile(R[t-20:t+1], (n, 1))                       # t-20..t
    if deterministic_mean:   # expected rain per future day under the weights (average of sampled-years windows, offset 0)
        fut = np.array([sum(w[k] * R[starts[k] + 1: starts[k] + 1 + HORIZON] for k in range(len(starts)))])
    else:
        pick = rng.choice(len(starts), size=n, p=w); off = rng.integers(-10, 11, size=n)
        fut = np.array([R[starts[p] + o + 1: starts[p] + o + 1 + HORIZON] for p, o in zip(pick, off)])
    exit_day = np.full(n, np.inf); alive = np.ones(n, bool)
    for s in range(HORIZON):
        rr = np.concatenate([rain_hist[:, -20:], fut[:, s:s+1]], axis=1)   # t+s-19 .. t+s+1  (21 + 1)
        rr = np.concatenate([rain_hist[:, -21:], fut[:, s:s+1]], axis=1) if rain_hist.shape[1] >= 21 else rr
        F = np.array([feats(Lmem[i], rr[i], (doy[t] + s) % 365 + 1) for i in range(n)])
        dL = mdl.predict(F)
        newL = Lmem[:, -1] + dL
        crossed = alive & (newL < STAGE)
        exit_day[crossed] = s + 1; alive &= ~crossed
        Lmem = np.concatenate([Lmem[:, 1:], newL[:, None]], axis=1)
        rain_hist = np.concatenate([rain_hist, fut[:, s:s+1]], axis=1)
        if not alive.any(): break
    return exit_day

bins = [(0, 7), (7, 14), (14, 30), (30, 60), (60, 120)]
res = {b: [] for b in bins}
res_det = {b: [] for b in bins}
for (a, bidx, crest) in episodes:
    ex_years = sorted({days[i].year for i in range(max(0, a - 60), min(len(days), bidx + 60))})
    mdl = fit(ex_years)
    exit_i = bidx + 1
    issue_days = [t for t in range(crest, bidx, 2)]            # every 2nd falling-limb day
    for t in issue_days:
        true = exit_i - t
        if true > HORIZON: continue
        ed = rollout(mdl, t, ex_years)
        q = np.percentile(ed, [5, 25, 50, 75, 95])
        det = rollout(mdl, t, ex_years, deterministic_mean=True)[0]
        for b in bins:
            if b[0] <= true < b[1]:
                res[b].append((true, q)); res_det[b].append((true, det))
    print('done episode', days[a], flush=True)

print(f'\nSTAGE {STAGE} ft, {NMEM} members, horizon {HORIZON} d')
print('true lead (d) |   n | median |err| (ensemble median) | within +-2d | within +-25% | 50% band cov | 90% band cov | median |err| (mean-rain run)')
for b in bins:
    r = res[b]
    if not r: continue
    t = np.array([x[0] for x in r]); q = np.array([x[1] for x in r])
    err = np.abs(q[:, 2] - t); fin = np.isfinite(err)
    e2 = np.where(fin, err, 1e9)
    c50 = np.mean((q[:, 1] <= t) & (t <= q[:, 3])); c90 = np.mean((q[:, 0] <= t) & (t <= q[:, 4]))
    de = np.array([abs(d - tt) if np.isfinite(d) else 1e9 for tt, d in res_det[b]])
    print(f'{b[0]:>3}-{b[1]:<3}       | {len(r):>3} | {np.median(e2):8.1f}                  | {np.mean(e2<=2):5.0%}       | {np.mean(e2<=0.25*np.maximum(t,1)):5.0%}        | {c50:5.0%}        | {c90:5.0%}        | {np.median(de):6.1f}')
