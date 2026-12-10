import json

data = json.load(open('harney_basin.json'))
geom = data['features'][0]['geometry']
polys = geom['coordinates']  # MultiPolygon: list of polygons, each a list of rings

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
    # poly[0] = outer ring, poly[1:] = holes
    if not point_in_ring(x, y, poly[0]):
        return False
    for hole in poly[1:]:
        if point_in_ring(x, y, hole):
            return False
    return True

def point_in_multipolygon(x, y, multipoly):
    return any(point_in_polygon(x, y, poly) for poly in multipoly)

all_lons = [pt[0] for poly in polys for ring in poly for pt in ring]
all_lats = [pt[1] for poly in polys for ring in poly for pt in ring]
lon_min, lon_max = min(all_lons), max(all_lons)
lat_min, lat_max = min(all_lats), max(all_lats)

for res in [0.2, 0.15, 0.12, 0.1]:
    n = 0
    lat = lat_min
    while lat <= lat_max:
        lon = lon_min
        while lon <= lon_max:
            if point_in_multipolygon(lon, lat, polys):
                n += 1
            lon += res
        lat += res
    print(f'resolution {res} deg -> {n} points inside basin')

RES = 0.15
grid = []
lat = lat_min
while lat <= lat_max:
    lon = lon_min
    while lon <= lon_max:
        if point_in_multipolygon(lon, lat, polys):
            grid.append((round(lat, 4), round(lon, 4)))
        lon += RES
    lat += RES

print()
print(f'Final grid at {RES} deg: {len(grid)} points')
for p in grid:
    print(' ', p)

json.dump(grid, open('basin_grid_points.json', 'w'))
