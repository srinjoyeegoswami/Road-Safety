import os
import json
import sys
from app.osm_fetch import fetch_curves_around

def main():
    lat = float(sys.argv[1]) if len(sys.argv) > 1 else 26.91243
    lon = float(sys.argv[2]) if len(sys.argv) > 2 else 75.78727
    radius_m = int(sys.argv[3]) if len(sys.argv) > 3 else 1500

    print(f"Fetching real OSM curves around ({lat}, {lon}) within {radius_m} m...")
    curves = fetch_curves_around(lat, lon, radius_m=radius_m)

    os.makedirs("data", exist_ok=True)
    out_path = os.path.join("data", "curves_real.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(curves, f, indent=2)

    is_live = any(c["id"].startswith("live_") for c in curves)
    source = "LIVE OpenStreetMap" if is_live else "OFFLINE fallback (Overpass unreachable/timed out)"
    print(f"Saved {len(curves)} curves to {out_path} [{source}]")
    for c in curves[:6]:
        print(f"  - {c['id']:<15} | R={c['radius_m']:>5} m | ({c['lat']}, {c['lon']}) | hdg={c['heading']}")

if __name__ == "__main__":
    main()