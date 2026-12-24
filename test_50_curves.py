import json
import math
import sys
import time
import urllib.request

API = "http://127.0.0.1:8000"
CURVES_FILE = "data/curves_real.json"

START_DIST_M = 120.0    # Start 120m before each curve
START_SPEED_KMH = 80.0
CONDITION = "dry"
MAX_CURVES = 50
VALID_VEHICLES = ("bike", "car", "truck")


def request_json(method: str, url: str, payload) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method=method
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def choose_vehicle() -> str:
    if len(sys.argv) > 1 and sys.argv[1].lower() in VALID_VEHICLES:
        return sys.argv[1].lower()
    choice = input("Select vehicle (bike / car / truck): ").strip().lower()
    if choice not in VALID_VEHICLES:
        print(f"Invalid choice '{choice}'. Use: bike, car, or truck")
        sys.exit(1)
    return choice


def main():
    vehicle_type = choose_vehicle()
    with open(CURVES_FILE, "r", encoding="utf-8") as f:
        curves = json.load(f)

    # Auto-load curves into the running server
    request_json("PUT", f"{API}/curves", curves)
    targets = curves[:MAX_CURVES]
    print(f"Loaded {len(curves)} curves. Simulating {len(targets)} curves ({vehicle_type.upper()} @ {START_SPEED_KMH} km/h)...\n")

    base_ts = int(time.time())

    for idx, c in enumerate(targets, start=1):
        rad = math.radians(c["heading"])
        cos_lat = math.cos(math.radians(c["lat"]))
        dist = START_DIST_M
        speed = START_SPEED_KMH
        device_id = f"sim_{vehicle_type}_{idx}"

        speed_history = [round(speed, 1)]
        intervened = False
        safe_speed = None

        for step in range(25):  # up to 25 seconds (1s per step)
            cur_lat = c["lat"] - (dist / 111320.0) * math.cos(rad)
            cur_lon = c["lon"] - (dist / (111320.0 * cos_lat)) * math.sin(rad)

            body = {
                "device_id": device_id,
                "vehicle_type": vehicle_type,
                "ts": base_ts + idx * 100 + step,
                "lat": round(cur_lat, 6),
                "lon": round(cur_lon, 6),
                "heading": c["heading"],
                "speed_kmh": round(speed, 1),
                "gps_accuracy_m": 5,
                "brake_pressed": False,
                "throttle_pct": 80,
                "override": False,
                "condition": CONDITION,
            }
            res = request_json("POST", f"{API}/speed/evaluate", body)
            safe_speed = res.get("safe_speed_kmh")

            # Feed the backend's new speed cap into the next second
            cap = res.get("speed_cap_kmh")
            if cap is not None and cap < speed:
                speed = cap
                intervened = True
                speed_history.append(round(speed, 1))

            dist -= speed / 3.6
            if dist <= 5.0:
                break

        trail = " -> ".join(str(s) for s in speed_history)
        status = "INTERVENED" if intervened else "CLEAR/WARN"
        print(
            f"[{idx:>2}/{len(targets)}] {c['id']:<13} | R={c['radius_m']:>5}m | "
            f"safe={str(safe_speed):<5} | {status:<10} | {trail}"
        )


if __name__ == "__main__":
    main()