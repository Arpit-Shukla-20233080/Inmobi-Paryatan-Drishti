"""Generate offline district placements from the packaged UP geoBoundaries polygons."""
import json
from pathlib import Path

output = Path(__file__).resolve().parents[1] / "frontend/public/geo"

def polygons(feature):
    geometry = feature["geometry"]
    return [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]

def inside_ring(point, ring):
    x,y = point
    return sum((a[1]>y)!=(b[1]>y) and x < (b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]
               for a,b in zip(ring,ring[1:])) % 2 == 1

def inside(point, poly):
    return inside_ring(point,poly[0]) and not any(inside_ring(point,r) for r in poly[1:])

def representative(feature):
    # Pick a point on the largest ring's interior, closest to its bounding-box center.
    poly = max(polygons(feature),key=lambda p: abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(p[0],p[0][1:]))))
    xs,ys = zip(*poly[0])
    left,bottom,right,top = min(xs),min(ys),max(xs),max(ys)
    candidates = [(left+(right-left)*i/24,bottom+(top-bottom)*j/24)
                  for i in range(1,24) for j in range(1,24) if inside(
                    (left+(right-left)*i/24,bottom+(top-bottom)*j/24),poly)]
    x,y = min(candidates,key=lambda p:(p[0]-(left+right)/2)**2+(p[1]-(bottom+top)/2)**2)
    return [round(y,6),round(x,6)]

def save(name, doc):
    (output/name).write_text(json.dumps(doc,separators=(",",":")),encoding="utf-8")

# The packaged district boundaries are the reproducible, offline input.
districts = json.loads((output / "up-districts.geojson").read_bytes())["features"]
aliases = {"Faizabad": "Ayodhya", "Allahabad": "Prayagraj", "Shrawasti": "Shravasti"}
places = {}
for feature in districts:
    name = feature["properties"]["shapeName"]
    display = aliases.get(name, name)
    y, x = representative(feature)
    places[display] = dict(latitude=y, longitude=x, location_precision="DISTRICT_LEVEL",
                           is_synthetic=True, location_source=feature["properties"]["shapeID"])
assert len(places) == len(districts) == 75
save("up-placements.json", places)
print(f"Generated {len(places)} district placements")
