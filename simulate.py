"""4 curves x bike/car/truck, using the same loop as the web demo.

Each run starts 160 m before a curve at 80 km/h with a driver who never
responds (worst case), so the result shows what the system does on its own.
Writes results_4_curves.csv.
"""
import csv
import os

from app.curves import CurveIndex
from app.engine import SessionState, Telemetry, evaluate, safe_speed_ms, PROFILES, KMH

HERE = os.path.dirname(os.path.abspath(__file__))
IDX = CurveIndex.from_file(os.path.join(HERE, "data", "curves_sample.json"))
M_PER_DEG = 111320.0
START_KMH, START_DIST_M = 80.0, 160.0


def run(curve, vehicle, condition="dry", start_kmh=START_KMH, start_dist=START_DIST_M):
    st, speed, dist, t, auto = SessionState(), start_kmh, start_dist, 0, False
    while True:
        d = evaluate(st, Telemetry("sim", vehicle, t, curve.lat - dist / M_PER_DEG, curve.lon, curve.heading,
                                   speed, condition=condition), IDX)
        auto = auto or d.action == "limit_speed"
        if d.speed_cap_kmh is not None and d.speed_cap_kmh < speed:
            speed = d.speed_cap_kmh
        dist -= speed / KMH
        t += 1
        if dist <= 5 or t > 30:
            break
    safe = safe_speed_ms(curve.radius_m, PROFILES[vehicle], condition) * KMH
    return {"curve": curve.id, "radius_m": curve.radius_m, "vehicle": vehicle, "start_kmh": start_kmh,
            "safe_kmh": round(safe, 1), "entry_kmh": round(speed, 1), "auto_slow": auto,
            "result": "SAFE" if speed <= 1.10 * safe else "TOO FAST"}


if __name__ == "__main__":
    rows = [run(c, v) for v in ("bike", "car", "truck") for c in IDX.curves]
    print(f"{'vehicle':7} {'curve':5} {'radius':>6} {'start':>5} {'safe':>6} {'entry':>6} {'auto-slow':>9}  result")
    for r in rows:
        print(f"{r['vehicle']:7} {r['curve']:5} {r['radius_m']:6} {r['start_kmh']:5.0f} {r['safe_kmh']:6} "
              f"{r['entry_kmh']:6} {str(r['auto_slow']):>9}  {r['result']}")
    with open(os.path.join(HERE, "results_4_curves.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("\nSaved results_4_curves.csv")
