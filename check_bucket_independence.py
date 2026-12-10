"""Are the 1-2ft and 2ft+ delta buckets really ~443/~209 independent events, or is that mostly
one slow-moving lake level staying elevated for days and getting counted many times over as
separate overlapping 6-hourly issue times? Groups samples into contiguous "episodes" (new episode
whenever the gap between consecutive sample dates exceeds a few days) and reports both the
per-sample and the per-episode picture."""
import json, datetime

d = json.load(open('height_delta_grading.json'))
results = d['results']

def episodes_for(lo, hi):
    rows = sorted([r for r in results if lo <= abs(r['actual_delta']) < hi], key=lambda r: r['date'])
    eps = []
    cur = []
    prev_dt = None
    for r in rows:
        dt = datetime.datetime.fromisoformat(r['date'])
        if prev_dt is not None and (dt - prev_dt) > datetime.timedelta(days=3):
            eps.append(cur); cur = []
        cur.append(r)
        prev_dt = dt
    if cur: eps.append(cur)
    return eps

for label, lo, hi in [('0.50-1.00', 0.5, 1.0), ('1.00-2.00', 1.0, 2.0), ('2.00+', 2.0, 100)]:
    eps = episodes_for(lo, hi)
    print(f'\n=== bucket {label}: {sum(len(e) for e in eps)} samples across {len(eps)} episodes ===')
    ep_medians = []
    for e in sorted(eps, key=len, reverse=True)[:12]:
        start, end = e[0]['date'][:10], e[-1]['date'][:10]
        pcts = sorted(r['pct_error'] for r in e)
        med = pcts[len(pcts)//2]
        ep_medians.append(med)
        print(f'  {start} to {end}  n={len(e):>3}  episode median pct_error={med:+7.1f}%')
    all_ep_medians = []
    for e in eps:
        pcts = sorted(r['pct_error'] for r in e)
        all_ep_medians.append(pcts[len(pcts)//2])
    all_ep_medians.sort()
    n = len(all_ep_medians)
    print(f'  -> median OF episode medians (one vote per independent episode, n={n} episodes): '
          f'{all_ep_medians[n//2]:+.1f}%')
