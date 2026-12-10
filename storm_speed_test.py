import math

def haversine_miles(lat1, lon1, lat2, lon2):
    R = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dlam/2)**2
    return 2 * R * math.asin(math.sqrt(a))

def parse_latlon(s):
    # e.g. "28.1N" / "81.3W"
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
            rows.append((date, time, parse_latlon(lat), parse_latlon(lon), int(wind)))
        storms[(name, storm_id)] = rows
        i += 1 + n
    else:
        i += 1

# target: (name substring, year, basin reference point near which to measure speed)
targets = [
    ('FAY', '2008'), ('IRMA', '2017'), ('IAN', '2022'), ('NICOLE', '2022'), ('MILTON', '2024'),
]

BASIN_LAT, BASIN_LON = 28.8, -81.3  # Sanford/Harney area

current_misses = {
    'TS Fay': -0.14, 'Irma': 0.07, 'Ian': 0.03, 'Nicole': -0.55, 'Milton': 1.65,
}
label_map = {'FAY': 'TS Fay', 'IRMA': 'Irma', 'IAN': 'Ian', 'NICOLE': 'Nicole', 'MILTON': 'Milton'}

print(f'{"storm":<10}{"closest_mi":>12}{"speed_mph":>12}{"|miss|":>10}')
results = []
for name, year in targets:
    match = None
    for (nm, sid), rows in storms.items():
        if nm == name and sid.endswith(year):
            match = rows
            break
    if match is None:
        print(f'{name} {year}: not found')
        continue
    # find the track point closest to the basin
    best_idx, best_dist = None, 1e9
    for idx, (date, time, lat, lon, wind) in enumerate(match):
        d = haversine_miles(lat, lon, BASIN_LAT, BASIN_LON)
        if d < best_dist:
            best_dist, best_idx = d, idx
    # compute forward speed using the fixes right around closest approach (+/- 1 six-hourly step)
    lo = max(0, best_idx - 1)
    hi = min(len(match) - 1, best_idx + 1)
    _, _, lat0, lon0, _ = match[lo]
    _, _, lat1, lon1, _ = match[hi]
    dist = haversine_miles(lat0, lon0, lat1, lon1)
    hours = (hi - lo) * 6
    speed = dist / hours if hours > 0 else None
    label = label_map[name]
    results.append((label, best_dist, speed, abs(current_misses[label])))
    print(f'{label:<10}{best_dist:>12.1f}{speed:>12.1f}{abs(current_misses[label]):>10.2f}')

def corr(xs, ys):
    n = len(xs)
    mx, my = sum(xs)/n, sum(ys)/n
    sxy = sum((x-mx)*(y-my) for x,y in zip(xs,ys))
    sxx = sum((x-mx)**2 for x in xs); syy = sum((y-my)**2 for y in ys)
    return sxy/(sxx*syy)**0.5 if sxx>0 and syy>0 else 0.0

speeds = [r[2] for r in results]
misses = [r[3] for r in results]
print(f'\ncorr(forward speed, |miss|) = {corr(speeds, misses):+.2f}  (n={len(results)})')
