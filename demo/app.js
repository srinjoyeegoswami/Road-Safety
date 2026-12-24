// Speed simulator. Talks only to the existing backend endpoints:
//   GET  /curves, GET /health, POST /speed/evaluate, POST /sos, GET /sos/alerts

const $ = (id) => document.getElementById(id);

const map = L.map("map").setView([26.9124, 75.7873], 14);

const esriLayer = L.tileLayer(
  "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
  { attribution: "Tiles &copy; Esri", maxZoom: 16 }
).addTo(map);

const cartoFallback = L.tileLayer(
  "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
  { attribution: "&copy; OpenStreetMap &copy; CARTO", maxZoom: 18 }
);

let tileErrors = 0;
esriLayer.on("tileerror", () => {
  tileErrors += 1;
  if (tileErrors >= 3 && !map.hasLayer(cartoFallback)) {
    map.removeLayer(esriLayer);
    cartoFallback.addTo(map);
  }
});

let curves = [];
let runQueue = [];   // pending {i, v} jobs for "Run all"
let markers = [];
let vehicleMarker = null;
let approachLine = null;
let timer = null;

const chart = new Chart($("speedChart").getContext("2d"), {
  type: "line",
  data: {
    labels: [],
    datasets: [
      { label: "Vehicle speed (km/h)", data: [], borderColor: "#ffffff",
        backgroundColor: "rgba(255,255,255,0.08)", tension: 0.2, fill: true },
      { label: "Safe speed (km/h)", data: [], borderColor: "#8e8e93",
        borderDash: [6, 4], tension: 0.2, fill: false, pointRadius: 0 },
    ],
  },
  options: {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    scales: {
      x: { ticks: { color: "#d4d4d4" }, grid: { color: "#262626" } },
      y: { beginAtZero: true, max: 120, ticks: { color: "#d4d4d4" }, grid: { color: "#262626" } },
    },
    plugins: { legend: { labels: { color: "#f5f5f7" } } },
  },
});

const RENDER_API = "https://road-safety-dldn.onrender.com";
$("apiUrl").value = RENDER_API;
const api = () => ($("apiUrl").value.trim() || RENDER_API).replace(/\/$/, "");

function setSystem(kind, title, msg) {
  $("stateLight").className = "light " + (kind || "");
  $("sysTitle").textContent = title;
  $("sysMsg").textContent = msg;
}

function setMode(text) { $("modeTag").textContent = text; }
function setReason(text) { $("reason").textContent = text; }

function curveColor(r) {
  if (r < 60) return "#f5f5f5";
  if (r < 120) return "#8e8e93";
  if (r < 220) return "#ffffff";
  return "#5a5a5e";
}

function getVehicleIcon(type) {
  const emoji = type === "bike" ? "🏍️" : type === "truck" ? "🚚" : "🚗";
  return L.divIcon({
    className: "vehicle-mini-icon",
    html: `<div style="font-size:28px;line-height:1;filter:drop-shadow(0 0 6px #000);transform:translate(-2px,-2px);">${emoji}</div>`,
    iconSize: [32, 32],
    iconAnchor: [16, 16],
  });
}

// Point `distM` metres before the curve, on the approach side defined by its heading.
function projectBehind(c, distM) {
  const rad = (c.heading * Math.PI) / 180;
  const cosLat = Math.cos((c.lat * Math.PI) / 180);
  return [
    c.lat - (distM / 111320) * Math.cos(rad),
    c.lon - (distM / (111320 * cosLat)) * Math.sin(rad),
  ];
}

function placeVehiclePreview() {
  const idx = $("curveSelect").value;
  if (idx === "" || !curves[idx]) return;
  const c = curves[idx];
  const dist = Number($("startDist").value);
  const pos = projectBehind(c, dist);
  const veh = $("vehicle").value;

  if (vehicleMarker) map.removeLayer(vehicleMarker);
  if (approachLine) map.removeLayer(approachLine);

  approachLine = L.polyline([pos, [c.lat, c.lon]], { color: "#fff", weight: 3, dashArray: "6,6" }).addTo(map);
  vehicleMarker = L.marker(pos, { icon: getVehicleIcon(veh) }).addTo(map);
  map.panTo([c.lat, c.lon]);
  setTimeout(() => map.invalidateSize(), 150);

  $("mDist").textContent = `${dist} m`;
  $("mRadius").textContent = `${c.radius_m} m`;
}

function cityKey() { return $("citySelect").value; }
function city() { return CITIES[cityKey()]; }

// Reads the curve list the backend currently holds and draws it on the map.
async function renderCurves(sourceLabel) {
  const c0 = city();
  let data;
  try {
    const res = await fetch(`${api()}/curves`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    data = await res.json();
  } catch (err) {
    setSystem("alert", "Backend unreachable", `${err.message}. Start the server and try again.`);
    setReason(`Could not reach ${api()}/curves. Start the backend (start-sos.bat) and reload.`);
    setMode("OFFLINE");
    return false;
  }

  curves = data;
  markers.forEach((m) => map.removeLayer(m));
  markers = [];
  if (vehicleMarker) { map.removeLayer(vehicleMarker); vehicleMarker = null; }
  if (approachLine) { map.removeLayer(approachLine); approachLine = null; }

  const sel = $("curveSelect");
  sel.innerHTML = "";

  if (!curves.length) {
    sel.innerHTML = '<option value="">No curves loaded</option>';
    setSystem("", "No curves", "The backend returned 0 curves");
    setReason("No curves for this city yet. Try Load city curves, or fetch live OSM curves.");
    setMode("NO DATA");
    return false;
  }

  curves.forEach((c, i) => {
    const label = c.name ? `${c.id} · ${c.name}` : c.id;
    sel.add(new Option(`${label} · R=${c.radius_m} m`, i));
    const m = L.circleMarker([c.lat, c.lon], {
      radius: 6, color: curveColor(c.radius_m), fillColor: curveColor(c.radius_m), fillOpacity: 0.8,
    })
      .addTo(map)
      .bindTooltip(`${c.id} · ${c.name || ""} | R=${c.radius_m} m`);
    m.on("click", () => { sel.value = i; placeVehiclePreview(); });
    markers.push(m);
  });

  sel.value = 0;
  const center = c0 && Array.isArray(c0.center) ? c0.center : [curves[0].lat, curves[0].lon];
  const zoom = c0 && c0.zoom ? Math.min(c0.zoom, 15) : 14;
  map.setView(center, zoom);
  placeVehiclePreview();
  setTimeout(() => map.invalidateSize(), 150);

  setSystem("on", `${sourceLabel}`, `${curves.length} curve(s) ready. Pick one and start.`);
  setReason(`${curves.length} curve(s) loaded for ${c0 ? c0.name : "this area"}. Pick a curve and click Start Simulation.`);
  setMode("READY");
  return true;
}

// Sends the selected city's curves to the backend, then shows them.
async function loadCurves() {
  stopSim();
  const c0 = city();
  setSystem("", `Loading ${c0.name}`, `Sending ${c0.curves.length} curves to ${api()}/curves`);
  try {
    const res = await fetch(`${api()}/curves`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(c0.curves),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
  } catch (err) {
    setSystem("alert", "Backend unreachable", `${err.message}. Start the server and try again.`);
    setReason(`Could not load ${c0.name}. Start the backend (start-sos.bat) and reload.`);
    setMode("OFFLINE");
    return;
  }
  await renderCurves(`${c0.name} loaded`);
}

// Downloads real road bends around the city from OpenStreetMap, with wider radius + preset fallback.
async function fetchLiveCurves() {
  stopSim();
  const c0 = city();
  setSystem("", "Fetching OpenStreetMap", `Searching around ${c0.name}. This can take 10–30 seconds.`);
  setMode("FETCHING");

  for (const radius_m of [3000, 8000]) {
    try {
      const res = await fetch(`${api()}/curves/fetch`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lat: c0.center[0], lon: c0.center[1], radius_m }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const j = await res.json();
      if (j.curves_loaded) {
        await renderCurves(`${c0.name} live curves (${radius_m / 1000} km)`);
        return;
      }
    } catch (err) {
      if (radius_m === 8000) {
        setSystem("alert", "Live fetch failed", `${err.message}. Falling back to city curves.`);
      }
    }
  }

  if (c0 && Array.isArray(c0.curves) && c0.curves.length) {
    await fetch(`${api()}/curves`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(c0.curves),
    });
    await renderCurves(`${c0.name} preset curves`);
    setReason(`OSM had no curves in range for ${c0.name}; loaded ${c0.curves.length} preset curves.`);
    return;
  }

  setSystem("", "No curves found", `OpenStreetMap had no bends near ${c0.name}.`);
  setMode("NO DATA");
}

function stopSim(message) {
  if (timer) clearInterval(timer);
  timer = null;
  setMode(message ? "IDLE" : $("modeTag").textContent);
  if (message) setSystem("on", "Simulation stopped", message);
}

function showDecision(d, speed, dist) {
  let led = d.led || "off";
  let levelName = d.level_name || "CLEAR";
  let reasonText = d.reason || "";

  // If the vehicle has already been slowed to within 10% of safe speed, show controlled (green)
  if (d.safe_speed_kmh != null && speed <= d.safe_speed_kmh * 1.10 && dist <= 15) {
    led = "green";
    levelName = "SAFE / CONTROLLED";
    reasonText = `Speed reduced to ${speed.toFixed(1)} km/h (safe: ${d.safe_speed_kmh} km/h). Ready for curve.`;
  }

  reasonText = reasonText
    .replaceAll("_", " ")
    .replace(/^\w/, (c) => c.toUpperCase());

  const ledEl = $("led");
  ledEl.className = `led ${led} led-${led}`;
  ledEl.setAttribute("data-led", led);

  $("levelText").textContent = levelName;
  $("ledText").textContent = `LED ${led.toUpperCase().replace("_", " ")}`;

  $("mSpeed").textContent = `${speed.toFixed(1)} km/h`;
  $("mSafe").textContent = d.safe_speed_kmh != null ? `${d.safe_speed_kmh} km/h` : "—";
  $("mDist").textContent = d.distance_m != null ? `${d.distance_m} m` : `${dist.toFixed(0)} m`;
  if (d.curve_radius_m != null) $("mRadius").textContent = `${d.curve_radius_m} m`;

  $("kAction").textContent = d.action || "none";
  $("kBrake").textContent = d.brake_light ? "ON" : "OFF";
  $("kDecel").textContent = d.decel_cmd ? `${d.decel_cmd} m/s²` : "—";
  $("kReach").textContent = d.action === "limit_speed"
    ? (d.reachable ? "Yes" : "No, driver must brake")
    : "—";

  setReason(reasonText);
}

function runNext() {
  if (!runQueue.length) return;
  const job = runQueue.shift();
  $("curveSelect").value = String(job.i);
  $("vehicle").value = job.v;
  placeVehiclePreview();
  startSim();
}

function runAllCurves() {
  if (!curves.length) { setReason("Load curves first."); return; }
  runQueue = [];
  ["bike", "car", "truck"].forEach((v) => curves.forEach((_, i) => runQueue.push({ i, v })));
  runNext();
}

function startSim() {
  stopSim();
  const idx = $("curveSelect").value;
  if (idx === "" || !curves[idx]) {
    setReason("Load curves and select one first.");
    return;
  }

  const c = curves[idx];
  const vehicle = $("vehicle").value;
  const condition = $("condition").value;
  let speed = Number($("startSpeed").value);
  let dist = Number($("startDist").value);
  const deviceId = `sim_${vehicle}_${Date.now()}`;
  let t = 0;
  let busy = false;

  if (vehicleMarker) vehicleMarker.setIcon(getVehicleIcon(vehicle));

  chart.data.labels = [];
  chart.data.datasets.forEach((d) => (d.data = []));
  chart.update();
  setMode("RUNNING");
  setSystem("on", "Simulation running", `Sending telemetry for ${vehicle} on ${c.id}`);

  const tick = async () => {
    if (busy) return;
    busy = true;
    try {
      const pos = projectBehind(c, dist);
      if (vehicleMarker) vehicleMarker.setLatLng(pos);
      if (approachLine) approachLine.setLatLngs([pos, [c.lat, c.lon]]);

      const body = {
        device_id: deviceId,
        vehicle_type: vehicle,
        ts: Math.floor(Date.now() / 1000) + t,
        lat: Number(pos[0].toFixed(6)),
        lon: Number(pos[1].toFixed(6)),
        heading: c.heading,
        speed_kmh: Number(speed.toFixed(1)),
        gps_accuracy_m: 5,
        brake_pressed: false,
        throttle_pct: 80,
        override: false,
        condition,
      };

      const res = await fetch(`${api()}/speed/evaluate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json();

      showDecision(d, speed, dist);
      chart.data.labels.push(`${t}s`);
      chart.data.datasets[0].data.push(Number(speed.toFixed(1)));
      chart.data.datasets[1].data.push(d.safe_speed_kmh);
      chart.update();

      if (d.speed_cap_kmh != null && d.speed_cap_kmh < speed) speed = d.speed_cap_kmh;
      dist -= speed / 3.6;
      t += 1;

      if (dist <= 5 || t > 30) {
        const crashed = d.safe_speed_kmh != null && speed > d.safe_speed_kmh * 1.25;
        if (crashed) {
          stopSim("CRASH DETECTED: entered curve too fast — sending SOS.");
          $("led").className = "led red_flash led-red_flash";
          $("led").setAttribute("data-led", "red_flash");
          $("levelText").textContent = "CRASH DETECTED · SOS SENT";
          $("ledText").textContent = "EMERGENCY SOS";
          setReason(
            `Impact at ${speed.toFixed(1)} km/h on a ${c.radius_m} m curve (safe: ${d.safe_speed_kmh} km/h). Emergency SOS triggered.`
          );
          if (vehicleMarker) {
            vehicleMarker.setIcon(
              L.divIcon({
                className: "vehicle-mini-icon",
                html: `<div style="font-size:32px;line-height:1;filter:drop-shadow(0 0 8px #ef4444);">💥</div>`,
                iconSize: [34, 34],
                iconAnchor: [17, 17],
              })
            );
          }
          await sendCrash();
          setTimeout(() => {
            window.location.href = "/demo/sos-dashboard.html";
          }, 1500);
        } else {
          stopSim("Finished: vehicle safely controlled through the curve.");
        }
        if (runQueue.length && !crashed) setTimeout(runNext, 2500);
      }
    } catch (err) {
      stopSim();
      setSystem("alert", "API error", err.message);
      setReason(`API error: ${err.message}`);
    } finally {
      busy = false;
    }
  };

  timer = setInterval(tick, 1400);
  tick();
}

function resetAll() {
  runQueue = [];
  stopSim();
  $("startSpeed").value = 80;
  $("startDist").value = 160;
  $("speedLabel").textContent = "80 km/h";
  $("distLabel").textContent = "160 m";

  chart.data.labels = [];
  chart.data.datasets.forEach((d) => (d.data = []));
  chart.update();

  ["mSpeed", "mSafe", "kAction", "kDecel", "kReach"].forEach((id) => ($(id).textContent = "—"));
  $("kBrake").textContent = "OFF";
  $("led").className = "led off led-off";
  $("led").setAttribute("data-led", "off");
  $("levelText").textContent = "CLEAR";
  $("ledText").textContent = "LED OFF";

  placeVehiclePreview();
  setSystem("", "System ready", "Waiting for simulation");
  setReason("Reset. Pick a curve and click Start Simulation.");
  setMode(curves.length ? "READY" : "IDLE");
}

async function sendCrash() {
  const veh = $("vehicle").value;
  let lat = null;
  let lon = null;
  if (vehicleMarker) {
    const p = vehicleMarker.getLatLng();
    lat = p.lat;
    lon = p.lng;
  } else if (curves.length) {
    lat = curves[0].lat;
    lon = curves[0].lon;
  }
  const speed = parseFloat($("mSpeed").textContent);

  setSystem("alert", "Sending crash SOS", "Posting to /sos");
  try {
    const res = await fetch(`${api()}/sos`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        device_id: `sim-${veh}`,
        trigger: "crash",
        vehicle_type: veh,
        lat,
        lon,
        speed_kmh: Number.isNaN(speed) ? null : speed,
        message: "Simulated crash from speed demo",
      }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const j = await res.json();
    $("sosStatus").textContent = `Alert ${j.id} sent`;
    $("sosDesc").textContent = j.nearest_police
      ? `Nearest police: ${j.nearest_police.name}, ${j.nearest_police.distance_km} km. Open the SOS dashboard to see it.`
      : "Open the SOS dashboard to see the alert.";
    $("sosTag").textContent = "SENT";
    setSystem("alert", "SOS sent", "The control room will see this alert on the dashboard.");
  } catch (err) {
    setSystem("alert", "SOS failed", err.message);
    setReason(`Could not send SOS: ${err.message}. Is the backend running?`);
  }
}

async function checkBackend() {
  try {
    const res = await fetch(`${api()}/health`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const h = await res.json();
    $("apiDot").className = "dot ok";
    $("apiText").textContent = `Backend online · ${h.curves_loaded} curves`;
  } catch {
    $("apiDot").className = "dot off";
    $("apiText").textContent = "Backend offline";
  }
}

async function pollLatestAlert() {
  try {
    const res = await fetch(`${api()}/sos/alerts?limit=1`, { cache: "no-store" });
    if (!res.ok) return;
    const items = await res.json();
    if (!items.length) return;
    const a = items[0];
    $("sosStatus").textContent = `Latest: ${a.trigger} · ${a.status}`;
    $("sosDesc").textContent = `${a.device_id} · ${new Date(a.received_at * 1000).toLocaleTimeString()}`;
    $("sosTag").textContent = a.status.toUpperCase();
  } catch {
    /* backend offline: keep the last known status */
  }
}

$("startSpeed").addEventListener("input", (e) => ($("speedLabel").textContent = `${e.target.value} km/h`));
$("startDist").addEventListener("input", (e) => {
  $("distLabel").textContent = `${e.target.value} m`;
  placeVehiclePreview();
});
$("vehicle").addEventListener("change", placeVehiclePreview);
$("curveSelect").addEventListener("change", placeVehiclePreview);
$("loadBtn").addEventListener("click", loadCurves);
$("fetchBtn").addEventListener("click", fetchLiveCurves);
$("citySelect").addEventListener("change", loadCurves);
$("startBtn").addEventListener("click", startSim);
$("stopBtn").addEventListener("click", () => { runQueue = []; stopSim("Stopped by user."); });
$("runAllBtn").addEventListener("click", runAllCurves);
$("resetBtn").addEventListener("click", resetAll);
$("sosBtn").addEventListener("click", sendCrash);
$("apiUrl").addEventListener("change", () => { loadCurves(); checkBackend(); });

Object.entries(CITIES).forEach(([key, c]) => $("citySelect").add(new Option(c.name, key)));
loadCurves();
checkBackend();
pollLatestAlert();
setInterval(checkBackend, 15000);
setInterval(pollLatestAlert, 5000);