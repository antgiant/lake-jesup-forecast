import json

BASINS = {
    'Harney': 'harney_basin.json',
    'Monroe': 'monroe_basin.json',
    'Jesup': 'jesup_basin.json',
    'Wekiva': 'wekiva_basin.json',
}

CURRENT_ROSTER = {
    'SFB': 'Orlando Sanford Intl (local station for Harney/Monroe/Jesup)',
    'MLB': 'Melbourne (upper-basin, weight 0.3)',
    'VRB': 'Vero Beach Muni (upper-basin, weight 0.5)',
    'XMR': 'Cape Canaveral AFS Skid Strip (upper-basin, weight 0.2)',
}

def point_in_ring(x, y, ring):
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-15) + xi):
            inside = not inside
        j = i
    return inside

def point_in_polygon(x, y, poly):
    if not point_in_ring(x, y, poly[0]):
        return False
    for hole in poly[1:]:
        if point_in_ring(x, y, hole):
            return False
    return True

def point_in_geom(x, y, geom):
    if geom['type'] == 'Polygon':
        return point_in_polygon(x, y, geom['coordinates'])
    elif geom['type'] == 'MultiPolygon':
        return any(point_in_polygon(x, y, poly) for poly in geom['coordinates'])
    return False

basins = {}
for name, path in BASINS.items():
    data = json.load(open(path))
    feat = data['features'][0]
    basins[name] = feat['geometry']

stations = json.load(open('fl_asos_stations.json'))
print(f"Loaded {len(stations['features'])} FL ASOS stations\n")

hits = {name: [] for name in BASINS}
for feat in stations['features']:
    sid = feat['properties'].get('sid') or feat['properties'].get('id')
    sname = feat['properties'].get('sname') or feat['properties'].get('station_name', '')
    lon, lat = feat['geometry']['coordinates']
    for basin_name, geom in basins.items():
        if point_in_geom(lon, lat, geom):
            hits[basin_name].append((sid, sname, lat, lon))

for basin_name in BASINS:
    print(f'=== {basin_name} basin ===')
    for sid, sname, lat, lon in sorted(hits[basin_name]):
        flag = '  [ALREADY USED]' if sid in CURRENT_ROSTER else '  [NOT currently used]'
        print(f'  {sid:<6}{sname:<40}{lat:>9.4f},{lon:>10.4f}{flag}')
    if not hits[basin_name]:
        print('  (no ASOS stations found inside this basin polygon)')
    print()

print('=== Current roster recap ===')
for sid, desc in CURRENT_ROSTER.items():
    print(f'  {sid}: {desc}')
