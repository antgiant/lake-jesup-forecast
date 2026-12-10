import json, math

BASINS = {
    'Harney': 'harney_basin.json',
    'Monroe': 'monroe_basin.json',
    'Jesup': 'jesup_basin.json',
    'Wekiva': 'wekiva_basin.json',
}
CURRENT = {'SFB', 'MLB', 'VRB', 'XMR'}

def all_points(geom):
    polys = geom['coordinates'] if geom['type'] == 'MultiPolygon' else [geom['coordinates']]
    return [pt for poly in polys for ring in poly for pt in ring]

def min_dist_miles(lon, lat, pts):
    # crude but fine at this scale: equirectangular approx
    best = 1e9
    coslat = math.cos(math.radians(lat))
    for plon, plat in pts:
        dx = (plon - lon) * coslat
        dy = (plat - lat)
        d = math.hypot(dx, dy) * 69.0
        if d < best:
            best = d
    return best

basins = {}
for name, path in BASINS.items():
    d = json.load(open(path))
    geom = d['features'][0]['geometry']
    basins[name] = all_points(geom)

stations = json.load(open('fl_asos_stations.json'))['features']

for basin_name, pts in basins.items():
    print(f'=== Nearest ASOS stations to {basin_name} basin boundary (outside or inside) ===')
    rows = []
    for f in stations:
        sid = f['properties']['sid']
        sname = f['properties']['sname']
        lon, lat = f['geometry']['coordinates']
        d = min_dist_miles(lon, lat, pts)
        rows.append((d, sid, sname, lat, lon))
    rows.sort()
    for d, sid, sname, lat, lon in rows[:8]:
        used = ' [ALREADY USED]' if sid in CURRENT else ''
        print(f'  {d:6.1f} mi  {sid:<6}{sname:<30}{lat:>9.4f},{lon:>10.4f}{used}')
    print()
