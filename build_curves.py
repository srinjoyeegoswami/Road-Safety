import json
import math
import os
import sys
import numpy as np
import osmnx as ox
import requests
from pyproj import Transformer
from scipy.signal import savgol_filter
from shapely.geometry import LineString
from shapely.ops import linemerge

API_URL = "http://127.0.0.1:8000/curves"

RESAMPLE_STEP_M = 10.0
CURVE_RADIUS_THRESHOLD_M = 500.0  # tighter than 500 m = curve
MIN_CURVE_POINTS = 3              # ~30 m minimum curve length
MAX_CURVES_TO_KEEP = 3            # top 3 sharpest curves (x2 directions = 6 entries)


def get_utm_epsg(lat: float, lon: float) -> str:
    """Auto-select the correct UTM zone for any GPS coordinate on Earth."""
    zone = int((lon + 180) // 6) + 1
    return f"EPSG:{32600 + zone}" if lat >= 0 else f"EPSG:{32700 + zone}"


def bearing_deg(x1: float, y1: float, x2: float, y2: float) -> float:
    """Compass bearing (0=N, 90=E, 180=S, 270=W) in flat UTM meters."""
    dx = x2 - x1
    dy = y2 - y1
    return (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0


def menger_radius(p1, p2, p3) -> float:
    """Radius of the circle passing through 3 consecutive points."""
    a = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    b = math.hypot(p3[0] - p2[0], p3[1] - p2[1])
    c = math.hypot(p3[0] - p1[0], p3[1] - p1[1])
    area = 0.5 * abs((p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0]))
    if area < 1e-6:
        return 9999.0
    return (a * b * c) / (4.0 * area)


def build_curves(center_lat: float, center_lon: float, dist_m: int = 2000):
    utm_crs = get_utm_epsg(center_lat, center_lon)
    print(f"Fetching OpenStreetMap roads around ({center_lat}, {center_lon}) [radius={dist_m}m, {utm_crs}]...")

    G = ox.graph_from_point((center_lat, center_lon), dist=dist_m, network_type="drive")
    edges = ox.graph_to_gdfs(G, nodes=False)

    # Prefer major roads (trunk/primary/secondary) over tiny side lanes
    def is_major(hw):
        if isinstance(hw, list):
            return any(x in ("trunk", "primary", "secondary") for x in hw)
        return hw in ("trunk", "primary", "secondary")

    major = edges[edges["highway"].apply(is_major)]
    if major.empty:
        print("No major roads found; falling back to all drive edges.")
        major = edges

    to_utm = Transformer.from_crs("EPSG:4326", utm_crs, always_xy=True)
    to_wgs = Transformer.from_crs(utm_crs, "EPSG:4326", always_xy=True)

    # Merge connected segments and scan ALL road segments (not just the longest one)
    merged = linemerge(list(major.geometry))
    lines = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
    lines = [g for g in lines if len(g.coords) >= 3]
    print(f"Scanning {len(lines)} road segments across {dist_m}m radius...")

    curve_stats = []
    for best_line_wgs in lines:
        utm_coords = [to_utm.transform(lon, lat) for lon, lat in best_line_wgs.coords]
        line_utm = LineString(utm_coords)
        n_pts = int(line_utm.length // RESAMPLE_STEP_M)
        if n_pts < 10:
            continue

        pts = [line_utm.interpolate(i * RESAMPLE_STEP_M) for i in range(n_pts)]
        xs = np.array([p.x for p in pts])
        ys = np.array([p.y for p in pts])

        win = min(7, n_pts if n_pts % 2 == 1 else n_pts - 1)
        if win >= 5:
            xs = savgol_filter(xs, window_length=win, polyorder=2)
            ys = savgol_filter(ys, window_length=win, polyorder=2)
        smoothed = list(zip(xs, ys))

        radii = [9999.0] * len(smoothed)
        for i in range(2, len(smoothed) - 2):
            radii[i] = menger_radius(smoothed[i - 2], smoothed[i], smoothed[i + 2])

        start = None
        for i, r in enumerate(radii):
            if r < CURVE_RADIUS_THRESHOLD_M:
                if start is None:
                    start = i
            else:
                if start is not None and (i - start) >= MIN_CURVE_POINTS:
                    s, e = start, i - 1
                    min_r = min(radii[s : e + 1])
                    length_m = max((e - s) * RESAMPLE_STEP_M, 10.0)
                    curve_stats.append((
                        min_r,
                        length_m,
                        smoothed[s],
                        smoothed[min(s + 1, e)],
                        smoothed[e],
                        smoothed[max(e - 1, s)],
                    ))
                start = None

        if start is not None and (len(radii) - start) >= MIN_CURVE_POINTS:
            s, e = start, len(radii) - 1
            min_r = min(radii[s : e + 1])
            length_m = max((e - s) * RESAMPLE_STEP_M, 10.0)
            curve_stats.append((
                min_r,
                length_m,
                smoothed[s],
                smoothed[min(s + 1, e)],
                smoothed[e],
                smoothed[max(e - 1, s)],
            ))

    if not curve_stats:
        raise ValueError("No sharp curves found here. Try increasing CURVE_RADIUS_THRESHOLD_M or dist_m.")

    # Rank sharpest first and keep top N
    curve_stats.sort(key=lambda x: x[0])
    curve_stats = curve_stats[:MAX_CURVES_TO_KEEP]

    # Emit BOTH travel directions per curve (CurveIn schema)
    curves_out = []
    for rank, (min_r, length_m, p_start, p_after, p_end, p_before) in enumerate(curve_stats, start=1):
        lon_f, lat_f = to_wgs.transform(p_start[0], p_start[1])
        heading_f = bearing_deg(p_start[0], p_start[1], p_after[0], p_after[1])

        lon_r, lat_r = to_wgs.transform(p_end[0], p_end[1])
        heading_r = bearing_deg(p_end[0], p_end[1], p_before[0], p_before[1])

        radius_clean = round(max(float(min_r), 10.0), 1)
        length_clean = round(float(length_m), 1)

        curves_out.append({
            "id": f"osm_c{rank}_fwd",
            "lat": round(lat_f, 6),
            "lon": round(lon_f, 6),
            "heading": round(heading_f, 1),
            "radius_m": radius_clean,
            "length_m": length_clean,
            "confidence": 0.9,
            "name": f"OSM Curve {rank} (Forward)",
        })
        curves_out.append({
            "id": f"osm_c{rank}_rev",
            "lat": round(lat_r, 6),
            "lon": round(lon_r, 6),
            "heading": round(heading_r, 1),
            "radius_m": radius_clean,
            "length_m": length_clean,
            "confidence": 0.9,
            "name": f"OSM Curve {rank} (Reverse)",
        })

    os.makedirs("data", exist_ok=True)
    out_path = "data/curves_real.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(curves_out, f, indent=2)
    print(f"Saved {len(curves_out)} entries ({len(curve_stats)} curves x 2 directions) to {out_path}")

    # Push directly to the running backend
    try:
        resp = requests.put(API_URL, json=curves_out, timeout=5)
        print(f"PUT /curves -> HTTP {resp.status_code}: {resp.text}")
    except requests.RequestException as exc:
        print(f"Saved JSON, but could not reach {API_URL}: {exc}")

    return curves_out


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python build_curves.py <lat> <lon> [dist_m]")
        sys.exit(1)

    lat_arg = float(sys.argv[1])
    lon_arg = float(sys.argv[2])
    dist_arg = int(sys.argv[3]) if len(sys.argv) >= 4 else 2000
    build_curves(lat_arg, lon_arg, dist_arg)