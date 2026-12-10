"""check_feeder_creek_predictability.py found creek GAGE HEIGHT correlates with Jesup's own level
even with no rain involved (r=0.55-0.74) - backwater contamination. I pivoted to DISCHARGE
specifically because it should be less prone to this (flow volume vs. a stage reading pushed up
by downstream backwater) - but under genuine backwater/submergence, a simple stage-discharge
rating curve can also give unreliable discharge values, so check directly rather than assume.
"""
import datetime, math
import predict_jesup_crest as p1

START = '2015-01-01'

def fetch_dv(site, parm):
    return {d.isoformat(): v for d, v in p1.fetch_usgs_dv_series(site, parm, START).items()}

econ_q = fetch_dv('02233500', '00060')
howell_q = fetch_dv('02234344', '00060')
soldier_q = fetch_dv('02234384', '00060')
gee_q = fetch_dv('02234400', '00060')

jesup = {}
with open('jesup_harney_merged.csv') as f:
    next(f)
    for line in f:
        parts = line.strip().split(',')
        if len(parts) >= 2 and parts[1]:
            jesup[parts[0]] = float(parts[1])

def corr(xs, ys):
    n = len(xs)
    mx, my = sum(xs)/n, sum(ys)/n
    cov = sum((x-mx)*(y-my) for x,y in zip(xs,ys))/n
    sx = math.sqrt(sum((x-mx)**2 for x in xs)/n)
    sy = math.sqrt(sum((y-my)**2 for y in ys)/n)
    return cov/(sx*sy) if sx and sy else float('nan')

print('--- Same-day correlation: creek DISCHARGE vs Jesup level (no rain involved) ---')
for name, q in [('Econlockhatchee', econ_q), ('Howell Creek', howell_q), ('Soldier Creek', soldier_q), ('Gee Creek', gee_q)]:
    common = sorted(set(q) & set(jesup))
    xs = [q[d] for d in common]
    ys = [jesup[d] for d in common]
    r = corr(xs, ys)
    print(f'{name:16s} n={len(common):5d}  r={r:+.3f}')

print('\n--- Does the SAME correlation hold at LOW Jesup levels (little/no backwater possible) vs HIGH levels? ---')
print('(if backwater is the mechanism, r should be much weaker/near-zero at low Jesup levels)')
for name, q in [('Econlockhatchee', econ_q), ('Howell Creek', howell_q), ('Soldier Creek', soldier_q), ('Gee Creek', gee_q)]:
    common = sorted(set(q) & set(jesup))
    pairs = [(jesup[d], q[d]) for d in common]
    pairs.sort(key=lambda p: p[0])
    tercile = len(pairs) // 3
    low = pairs[:tercile]; high = pairs[2*tercile:]
    r_low = corr([p[0] for p in low], [p[1] for p in low])
    r_high = corr([p[0] for p in high], [p[1] for p in high])
    print(f'{name:16s} low-third jesup r={r_low:+.3f}   high-third jesup r={r_high:+.3f}')
