import json
from app.osm_fetch import _menger_radius, _bearing_deg, _haversine_m

with open("data/osm_raw.json", "r", encoding="utf-8") as f:
    data = json.load(f)

curves = []
idx = 1
for el in data.get("elements", []):
    geom = el.get("geometry", [])
    if len(geom) < 5:
        continue
    pts = [(g["lat"], g["lon"]) for g in geom]
    for i in range(2, len(pts) - 2, 2):
        p1, p2, p3 = pts[i - 2], pts[i], pts[i + 2]
        r = _menger_radius(p1, p2, p3)
        if 20.0 <= r <= 350.0:
            seg_len = round(_haversine_m(p1[0], p1[1], p3[0], p3[1]), 1)
            hdg_fwd = round(_bearing_deg(p1[0], p1[1], p2[0], p2[1]), 1)
            hdg_rev = round((hdg_fwd + 180.0) % 360.0, 1)
            curves.append({
                "id": f"live_c{idx}_fwd",
                "lat": round(p2[0], 6),
                "lon": round(p2[1], 6),
                "heading": hdg_fwd,
                "radius_m": round(r, 1),
                "length_m": max(seg_len, 25.0),
                "confidence": 0.9,
            })
            curves.append({
                "id": f"live_c{idx}_rev",
                "lat": round(p2[0], 6),
                "lon": round(p2[1], 6),
                "heading": hdg_rev,
                "radius_m": round(r, 1),
                "length_m": max(seg_len, 25.0),
                "confidence": 0.9,
            })
            idx += 1

with open("data/curves_real.json", "w", encoding="utf-8") as f:
    json.dump(curves, f, indent=2)

print(f"Converted {len(curves)} REAL OpenStreetMap curves -> data/curves_real.json")