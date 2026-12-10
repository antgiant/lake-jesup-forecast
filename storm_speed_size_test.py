import math

def haversine_miles(lat1, lon1, lat2, lon2):
    R = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dlam/2)**2
    return 2 * R * math.asin(math.sqrt(a))

def parse_latlon(s):
    val = float(s[:-1])
    if s[-1] in ('S', 'W'):
        val = -val
    return val

lines = open('hurdat2.txt', encoding='utf-8').read().splitlines()
storms = {}
i = 0
while i < len(lines):
    header = [p.strip() for p in lines[i].split(',')]
    if len(header) >= 3 and header[0].startswith('AL'):
        storm_id, name, n = header[0], header[1], int(header[2])
        rows = []
        for j in range(i+1, i+1+n):
            parts = [p.strip() for p in lines[j].split(',')]
            date, time, lat, lon, wind = parts[0], parts[1], parts[4], parts[5], parts[6]
            # 34kt radii: NE, SE, SW, NW at indices 8,9,10,11
            r34 = [int(parts[k]) for k in (8, 9, 10, 11)]
            rows.append((date, time, parse_latlon(lat), parse_latlon(lon), int(wind), r34))
        storms[(name, storm_id)] = rows
        i += 1 + n
    else:
        i += 1

targets = [('FAY', '2008'), ('IRMA', '2017'), ('IAN', '2022'), ('NICOLE', '2022'), ('MILTON', '2024')]
BASIN_LAT, BASIN_LON = 28.8, -81.3

current_misses = {'TS Fay': -0.14, 'Irma': 0.07, 'Ian': 0.03, 'Nicole': -0.55, 'Milton': 1.65}
label_map = {'FAY': 'TS Fay', 'IRMA': 'Irma', 'IAN': 'Ian', 'NICOLE': 'Nicole', 'MILTON': 'Milton'}

print(f'{"storm":<10}{"dist_mi":>9}{"speed_mph":>11}{"size_r34_mi":>13}{"exposure":>10}{"|miss|":>9}')
results = []
for name, year in targets:
    match = None
    for (nm, sid), rows in storms.items():
        if nm == name and sid.endswith(year):
            match = rows
            break
    if match is None:
        print(f'{name} {year}: not found'); continue
    best_idx, best_dist = None, 1e9
    for idx, (date, time, lat, lon, wind, r34) in enumerate(match):
        d = haversine_miles(lat, lon, BASIN_LAT, BASIN_LON)
        if d < best_dist:
            best_dist, best_idx = d, idx
    lo = max(0, best_idx - 1)
    hi = min(len(match) - 1, best_idx + 1)
    _, _, lat0, lon0, _, _ = match[lo]
    _, _, lat1, lon1, _, _ = match[hi]
    dist = haversine_miles(lat0, lon0, lat1, lon1)
    hours = (hi - lo) * 6
    speed = dist / hours if hours > 0 else None

    # size: average nonzero 34kt radius across nearby fixes (storm size is reported in nm; convert to mi)
    r34_vals = []
    for idx in range(max(0, best_idx - 1), min(len(match), best_idx + 2)):
        r34 = match[idx][5]
        nz = [v for v in r34 if v > 0]
        if nz:
            r34_vals.append(sum(nz) / len(nz))
    size_nm = sum(r34_vals) / len(r34_vals) if r34_vals else 0.0
    size_mi = size_nm * 1.15078

    exposure = size_mi / best_dist if best_dist > 0 else 0.0  # >1 means basin is inside the TS-wind/rain shield

    label = label_map[name]
    results.append((label, best_dist, speed, size_mi, exposure, abs(current_misses[label])))
    print(f'{label:<10}{best_dist:>9.1f}{speed:>11.1f}{size_mi:>13.1f}{exposure:>10.2f}{abs(current_misses[label]):>9.2f}')

def corr(xs, ys):
    n = len(xs)
    mx, my = sum(xs)/n, sum(ys)/n
    sxy = sum((x-mx)*(y-my) for x,y in zip(xs,ys))
    sxx = sum((x-mx)**2 for x in xs); syy = sum((y-my)**2 for y in ys)
    return sxy/(sxx*syy)**0.5 if sxx>0 and syy>0 else 0.0

dists = [r[1] for r in results]
speeds = [r[2] for r in results]
sizes = [r[3] for r in results]
exposures = [r[4] for r in results]
misses = [r[5] for r in results]
print(f'\ncorr(|miss|, closest_distance)      = {corr(misses, dists):+.2f}  (closer should be MORE negative if closeness matters)')
print(f'corr(|miss|, forward speed)         = {corr(misses, speeds):+.2f}')
print(f'corr(|miss|, size r34)              = {corr(misses, sizes):+.2f}')
print(f'corr(|miss|, exposure=size/dist)    = {corr(misses, exposures):+.2f}')
print('(n=5, very low statistical power - directional plausibility check only)')
