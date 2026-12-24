# Road Safety System: curve speed management + crash SOS

**Quick start:** `python run.py` (any OS; or `./start.sh`), or on Windows double-click `start-sos.bat`. Home page opens with links to everything.

| Page | URL (local) |
|---|---|
| Home | http://127.0.0.1:8000/ |
| Speed website (live curve simulator, has a "Simulate Crash -> SOS" button) | http://127.0.0.1:8000/demo/ |
| SOS app for the vehicle phone | http://127.0.0.1:8000/sos-app/ |
| SOS control-room dashboard | http://127.0.0.1:8000/demo/sos-dashboard.html |
| API docs | http://127.0.0.1:8000/docs |

Flow: phone GPS ticks -> `/speed/evaluate` (curve warnings) -> crash or SOS press -> `/sos` (adds last speed and
vehicle type, nearest police, optional SMS) -> dashboard shows the alert live. For a phone, run `ngrok http 8000`
and open the https link (GPS, motion sensor and siren need HTTPS).

## Curve-Aware Speed Management Backend

Given a vehicle's live position/speed, finds the curve ahead, computes the safe entry
speed for that vehicle type, warns the driver, and, only if the driver does not
respond, commands a gentle automatic speed limit.

## Run
    pip install -r requirements.txt
    python -m pytest -q          # 8 tests
    python simulate.py           # closed-loop scenarios (bike / car / truck)
    uvicorn app.main:app --reload   # docs at http://127.0.0.1:8000/docs

## API
| Method | Path | Purpose |
|---|---|---|
| POST | /speed/evaluate | Send one telemetry tick, get the decision (level, alert, speed cap) |
| PUT | /curves | Load curve table from the geometry pipeline |
| GET | /curves, /profiles, /interventions, /health | Inspect |

Example request: `{"device_id":"b1","vehicle_type":"bike","lat":22.6437,"lon":88.4,"heading":0,"speed_kmh":70}`

Key response fields: `level_name`, `action` (none | warn | limit_speed), `safe_speed_kmh`,
`speed_cap_kmh`, `decel_cmd`, `haptic_hz`, `led`, `brake_light`, `hazard`, `reachable`, `reason`.

## How it decides
1. Curve ahead = position AND heading match (ignores parallel roads and opposite carriageway).
2. `v_safe = sqrt(a_lat x radius)`; a_lat per vehicle (bike 2.5, car 3.0, truck 1.8 m/s2)
   times condition factor (dry 1.0, night 0.9, wet 0.7, fog 0.65).
3. `needed_decel = (v^2 - v_safe^2) / (2 x distance)` -> ADVISORY / WARNING / URGENT / INTERVENE.
4. Driver responding = measured deceleration is at least 60% of needed.
5. Auto-slow starts only if: not responding for 1.5 s (or physically needed immediately),
   GPS accuracy <= 15 m, curve confidence >= 0.7, no driver override.
6. Command: gentle decel (bike <= 1.2, car <= 2.5, truck <= 1.8 m/s2) to 105% of v_safe,
   brake lights + hazards on, control returned once target speed is reached.

## Safety design (say this to judges)
- Warn first; auto-slow is a fallback, never the first response.
- Bikes: throttle limiting only. No automatic braking (it can destabilise a leaning bike).
- Withholds intervention on poor GPS or uncertain geometry, and says so in `reason`.
- If auto-slow cannot be enough (`reachable=false`) it tells the driver to brake.
- Driver can override; every start/end/override is logged to `interventions.jsonl`.

## Limits and next steps
- `data/curves_sample.json` is SAMPLE data on a straight north-south line. Replace via
  `PUT /curves` with the geometry pipeline output (emit both travel directions per curve).
- Real actuation needs vehicle integration (ride-by-wire / ECU / retarder). This backend
  produces the command; the vehicle-side controller must enforce its own safety limits.
- Thresholds are literature-based starting values; tune with real ride data.
- Sessions are in memory; use Redis/DB for multiple server instances.

## SOS / crash alerts
Phone page `sos/index.html` detects a crash (accelerometer) or a manual SOS press, starts a siren and
POSTs the alert to `POST /sos`. The backend stores it, finds the nearest police station (OpenStreetMap)
and optionally sends SMS. Police/control room watches `demo/sos-dashboard.html`.

    uvicorn app.main:app --reload --host 0.0.0.0     # backend
    cd demo && python -m http.server 5500             # open http://localhost:5500/sos-dashboard.html
    cd sos  && python -m http.server 8001             # open http://localhost:8001 , set Backend SOS URL = http://127.0.0.1:8000/sos

| Method | Path | Purpose |
|---|---|---|
| POST | /sos | New alert (`trigger`: manual / crash / test, lat, lon, speed_kmh, contact_phone) |
| GET | /sos/alerts | Alerts, newest first |
| POST | /sos/{id}/status | acknowledged / resolved |

Optional SMS (Twilio): set `TWILIO_SID`, `TWILIO_TOKEN`, `TWILIO_FROM`, `SOS_NOTIFY_NUMBERS=+91...,+91...`.
Without them alerts still reach the dashboard. Phone browsers cannot silently call police, so the page also
opens the 112 call/SMS. Host the backend on HTTPS for use from a phone.
