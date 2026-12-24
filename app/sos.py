"""SOS / crash alert service.

POST /sos            receive an alert (manual button or auto crash detection)
GET  /sos/alerts     list alerts (newest first) for the dashboard
GET  /sos/{id}       one alert
POST /sos/{id}/status  acknowledge / resolve

Optional notifications (set as environment variables, all optional):
  TWILIO_SID, TWILIO_TOKEN, TWILIO_FROM   -> send SMS via Twilio
  SOS_NOTIFY_NUMBERS                      -> comma separated numbers, e.g. +91XXXXXXXXXX,+91YYYYYYYYYY
  SOS_FORWARD_URL                         -> forward the alert JSON to another webhook
Without these, alerts are still stored, shown on the dashboard and logged.
"""
from __future__ import annotations
import base64, json, math, os, time, urllib.parse, urllib.request, uuid
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .state import last_telemetry

router = APIRouter(prefix="/sos", tags=["sos"])

SOS_LOG = os.environ.get("SOS_LOG", os.path.join(os.path.dirname(__file__), "..", "sos_alerts.jsonl"))
EMERGENCY_NUMBER = "112"
_OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]

alerts: List[dict] = []


class SosIn(BaseModel):
    device_id: str = "unknown"
    trigger: Literal["manual", "crash", "test"] = "manual"
    vehicle_type: Optional[Literal["bike", "car", "truck"]] = None
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lon: Optional[float] = Field(default=None, ge=-180, le=180)
    gps_accuracy_m: Optional[float] = Field(default=None, ge=0)
    speed_kmh: Optional[float] = Field(default=None, ge=0, le=400)
    contact_phone: Optional[str] = None
    message: str = ""
    ts: float = Field(default_factory=time.time)


class StatusIn(BaseModel):
    status: Literal["new", "acknowledged", "resolved"]


def _haversine_km(a_lat, a_lon, b_lat, b_lon) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def nearest_police(lat: float, lon: float, radius_m: int = 10000) -> Optional[dict]:
    """Nearest police station from OpenStreetMap (Overpass). None if offline/not found."""
    q = (f'[out:json][timeout:8];(node["amenity"="police"](around:{radius_m},{lat},{lon});'
         f'way["amenity"="police"](around:{radius_m},{lat},{lon}););out center tags;')
    data = urllib.parse.urlencode({"data": q}).encode()
    for url in _OVERPASS:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=9) as r:
                els = json.loads(r.read().decode()).get("elements", [])
            best = None
            for e in els:
                elat = e.get("lat") or (e.get("center") or {}).get("lat")
                elon = e.get("lon") or (e.get("center") or {}).get("lon")
                if elat is None or elon is None:
                    continue
                d = _haversine_km(lat, lon, elat, elon)
                tags = e.get("tags", {})
                cand = {"name": tags.get("name", "Police station"), "lat": elat, "lon": elon,
                        "distance_km": round(d, 2), "phone": tags.get("phone") or tags.get("contact:phone")}
                if best is None or d < best["distance_km"]:
                    best = cand
            return best
        except Exception:
            continue
    return None


def _maps_link(lat, lon) -> Optional[str]:
    return f"https://maps.google.com/?q={lat},{lon}" if lat is not None and lon is not None else None


def _sms_text(a: dict) -> str:
    loc = a["maps_link"] or "location unknown"
    kind = "CRASH detected" if a["trigger"] == "crash" else "SOS"
    sp = f", speed {a['speed_kmh']:.0f} km/h" if a.get("speed_kmh") is not None else ""
    return f"{kind}! Vehicle {a['device_id']}{sp}. Location: {loc}"


def _twilio_sms(to: str, body: str) -> dict:
    sid, token, frm = os.environ.get("TWILIO_SID"), os.environ.get("TWILIO_TOKEN"), os.environ.get("TWILIO_FROM")
    if not (sid and token and frm):
        return {"to": to, "sent": False, "reason": "twilio not configured"}
    try:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
        data = urllib.parse.urlencode({"To": to, "From": frm, "Body": body}).encode()
        req = urllib.request.Request(url, data=data)
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode())
        with urllib.request.urlopen(req, timeout=10):
            pass
        return {"to": to, "sent": True}
    except Exception as e:
        return {"to": to, "sent": False, "reason": str(e)[:120]}


def _notify(alert: dict) -> List[dict]:
    results = []
    numbers = [n.strip() for n in os.environ.get("SOS_NOTIFY_NUMBERS", "").split(",") if n.strip()]
    if alert.get("contact_phone"):
        numbers.append(alert["contact_phone"])
    for n in dict.fromkeys(numbers):
        results.append(_twilio_sms(n, _sms_text(alert)))
    fwd = os.environ.get("SOS_FORWARD_URL")
    if fwd:
        try:
            req = urllib.request.Request(fwd, data=json.dumps(alert).encode(),
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=8).close()
            results.append({"to": fwd, "sent": True})
        except Exception as e:
            results.append({"to": fwd, "sent": False, "reason": str(e)[:120]})
    return results


def _persist(alert: dict) -> None:
    try:
        with open(SOS_LOG, "a") as f:
            f.write(json.dumps(alert) + "\n")
    except OSError:
        pass


@router.post("")
def create_alert(body: SosIn):
    has_fix = body.lat is not None and body.lon is not None
    alert = body.model_dump()
    ctx = last_telemetry.get(body.device_id)
    if ctx and time.time() - ctx.get("seen_at", 0) < 120:
        # connect with the speed engine: fill gaps from the last telemetry tick (< 2 min old)
        alert["vehicle_context"] = {"vehicle_type": ctx.get("vehicle_type"), "speed_kmh": ctx.get("speed_kmh"),
                                    "speed_level": ctx.get("level_name"), "curve_id": ctx.get("curve_id")}
        alert["vehicle_type"] = alert.get("vehicle_type") or ctx.get("vehicle_type")
        if alert.get("speed_kmh") is None:
            alert["speed_kmh"] = ctx.get("speed_kmh")
        if not has_fix:
            alert["lat"], alert["lon"] = ctx.get("lat"), ctx.get("lon")
            body.lat, body.lon = alert["lat"], alert["lon"]
            has_fix = body.lat is not None and body.lon is not None
    alert.update({
        "id": uuid.uuid4().hex[:8],
        "status": "new",
        "received_at": time.time(),
        "maps_link": _maps_link(body.lat, body.lon),
        "nearest_police": nearest_police(body.lat, body.lon) if has_fix and body.trigger != "test" else None,
        "emergency_number": EMERGENCY_NUMBER,
    })
    alert["notifications"] = _notify(alert) if body.trigger != "test" else []
    alerts.append(alert)
    del alerts[:-500]
    _persist(alert)
    return alert


@router.get("/alerts")
def list_alerts(limit: int = 50, status: Optional[str] = None):
    items = [a for a in alerts if status is None or a["status"] == status]
    return list(reversed(items))[:limit]


@router.get("/{alert_id}")
def get_alert(alert_id: str):
    for a in alerts:
        if a["id"] == alert_id:
            return a
    raise HTTPException(404, "alert not found")


@router.post("/{alert_id}/status")
def set_status(alert_id: str, body: StatusIn):
    a = get_alert(alert_id)
    a["status"] = body.status
    a[f"{body.status}_at"] = time.time()
    _persist({"id": alert_id, "status": body.status, "at": time.time()})
    return a
