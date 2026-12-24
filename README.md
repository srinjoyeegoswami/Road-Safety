# RoadSafe

RoadSafe is a FastAPI-based road safety system built to help drivers slow down safely before sharp curves, detect crashes, and coordinate SOS alerts across a unified backend.

Live Demo: https://road-safety-dldn.onrender.com/

## How We Built It

We built RoadSafe as a software-first backend and web suite around a closed-loop safety pipeline: **ingestion → physics evaluation → staged intervention (advisory, warning, urgent, intervention) → SOS response**. The FastAPI server powers curve geometry math, OpenStreetMap road data, speed evaluation, and alert routing while serving the homepage, simulator, control-room dashboard, and mobile SOS web app.

## What Makes RoadSafe Different

RoadSafe focuses on **closing the gap**—bringing ADAS-style physics and unified SOS response to low-cost, mixed-traffic roads without needing specialized vehicles or proprietary maps:

1. **Software-first, vehicle-agnostic accessibility:** Most auto-slowing and curve-warning tech lives inside expensive, newer cars with built-in ADAS. By modeling physics across **Bikes** ($1.2\ \text{m/s}^2$), **Cars** ($2.5\ \text{m/s}^2$), and **Trucks** ($1.8\ \text{m/s}^2$) using live OpenStreetMap geometry, this approach targets everyday, mixed-traffic roads—especially **two-wheelers and rural highways** (where India sees 46.2% two-wheeler and 70.8% rural fatalities).
2. **Closed-loop pipeline in one system:** Existing tools are fragmented. Navigation apps don't trigger roadside LEDs or evaluate vehicle-specific deceleration caps; crash detection apps don't actively prevent overspeeding on curves beforehand. This ties **ingestion → physics evaluation → staged intervention (advisory/warning/urgent/intervention) → SOS** into one unified architecture.
3. **Physics-based reachability, not static limits:** Static speed signs say *"40 km/h"* to everyone. Checking whether a specific vehicle can actually decelerate safely given **starting speed, distance remaining, road condition (dry/wet/night/fog), and curve radius** is a much more realistic control loop than a fixed threshold.
4. **Zero-cost, scalable road mapping:** Relying on live OpenStreetMap (OSM) data removes the need for expensive LiDAR surveys or proprietary HD maps to deploy the logic in a new city.

## What's Inside

* **Homepage (`index.html`)** — Quick overview and click-to-promote wireframe carousel linking to all tools.
* **Speed Simulator (`demo/`)** — Interactive Leaflet and Chart.js map to test safe speeds for bikes, cars, and trucks across dry, wet, night, and fog conditions.
* **SOS Dashboard (`demo/sos-dashboard.html`)** — Control-room view to track, acknowledge, and resolve live SOS alerts.
* **SOS Phone App (`sos/`)** — Mobile interface with a siren, live GPS, automatic crash detection (with a 10-second cancel window), and a **112** call backup.
* **Backend (`app/`)** — FastAPI server handling curve math, OSM curve fetching, speed evaluation (`/speed/evaluate`), and SOS endpoints (`/sos`, `/sos/alerts`).

## How to Run Locally

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Start the FastAPI backend:**
   ```bash
   python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```
   *(On Windows, you can also use `start-sos.bat`; on Unix/macOS, `start.sh`.)*

3. **Open in your browser:**
   * **Home:** `http://127.0.0.1:8000/`
   * **Speed Simulator:** `http://127.0.0.1:8000/demo/`
   * **SOS Dashboard:** `http://127.0.0.1:8000/demo/sos-dashboard.html`
   * **SOS Phone App:** `http://127.0.0.1:8000/sos-app/`
   * **Health Check:** `http://127.0.0.1:8000/health`
   * **API Docs:** `http://127.0.0.1:8000/docs`

> **Phone sensor testing over HTTPS:** Run `ngrok http 8000` in another terminal and open the `https://` URL on your phone so GPS, motion sensors, and audio work.

## Running Tests

```bash
pytest
```

## Disclaimer

Speed alerts and recommendations are advisory only—always drive safely. Browsers cannot silently place emergency calls; in a real emergency, call **112**.
