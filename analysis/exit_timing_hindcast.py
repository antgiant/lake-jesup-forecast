"""Hindcast of Jesup flood-stage EXIT timing (level-analog recession model), leave-one-episode-out.
Flood stage = STAGE (ft NAVD88). For each past episode and each day on the falling limb after the crest,
predict days-until-exit from the OTHER episodes only: for each, the time from when it last passed this
level on the way down to its own exit. Reports error by true lead-time bin."""
import csv, datetime as dt, numpy as np, sys
STAGE = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
d = {}
for r in csv.DictReader(open('jesup_harney_merged.csv')):
    d[dt.date.fromisoformat(r['date'])] = float(r['jesup_water_level_ft'])
days = sorted(d)
# fill 1-3 day gaps linearly
full = {}
for a, b in zip(days, days[1:]):
    full[a] = d[a]; g = (b - a).days
    if 1 < g <= 4:
        for k in range(1, g): full[a + dt.timedelta(k)] = d[a] + (d[b]-d[a]) * k / g
full[days[-1]] = d[days[-1]]
days = sorted(full); v = {x: full[x] for x in days}
eps = []; cur = None
for x in days:
    if v[x] >= STAGE:
        cur = cur or [x, x]; cur[1] = x
    else:
        if cur: eps.append(cur); cur = None
eps = [e for e in eps if max(v[x] for x in days if e[0] <= x <= e[1]) >= STAGE + 0.5]  # real events, not blips
rec = []  # per episode: list of (date, level, days_to_exit) for falling-limb days
for e in eps:
    seg = [x for x in days if e[0] <= x <= e[1]]
    crest = max(seg, key=lambda x: v[x])
    exit_day = e[1] + dt.timedelta(1)
    pts = [(x, v[x], (exit_day - x).days) for x in seg if x >= crest]
    rec.append((e, pts))
def analog(level, others):
    out = []
    for e, pts in others:
        # last day on the falling limb with level >= this one
        cand = [p for p in pts if p[1] >= level]
        if cand and cand[-1][1] - level < 0.3: out.append(cand[-1][2])
    return out
bins = [(0, 3), (3, 7), (7, 14), (14, 30), (30, 80)]
res = {b: [] for b in bins}
for i, (e, pts) in enumerate(rec):
    others = rec[:i] + rec[i+1:]
    for x, L, true in pts:
        a = analog(L, others)
        if len(a) < 3: continue
        q = np.percentile(a, [5, 25, 50, 75, 95])
        for b in bins:
            if b[0] <= true < b[1]: res[b].append((true, q))
print(f'STAGE {STAGE} ft; {len(rec)} episodes (crest >= {STAGE+0.5}):', [str(e[0]) for e, _ in rec])
print('lead bin(days) |   n | median |err| d | within +-2d | within +-25% | 50% band cov | 90% band cov')
for b in bins:
    r = res[b]
    if not r: continue
    err = np.array([abs(q[2]-t) for t, q in r]); t = np.array([t for t, _ in r])
    w2 = np.mean(err <= 2); w25 = np.mean(err <= 0.25*np.maximum(t, 1))
    c50 = np.mean([q[1] <= t <= q[3] for t, q in r]); c90 = np.mean([q[0] <= t <= q[4] for t, q in r])
    print(f'{b[0]:>3}-{b[1]:<3}        | {len(r):>3} | {np.median(err):6.1f}      | {w2:5.0%}       | {w25:5.0%}        | {c50:5.0%}        | {c90:5.0%}')
for L in (7.5, 7.0, 6.5, 6.0, 5.5):
    a = analog(L, rec)
    if a: print(f'from {L} ft: median {np.median(a):.0f} d to exit, 25-75% {np.percentile(a,25):.0f}-{np.percentile(a,75):.0f}, 5-95% {np.percentile(a,5):.0f}-{np.percentile(a,95):.0f} (n={len(a)})')
