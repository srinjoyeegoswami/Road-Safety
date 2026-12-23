"""FastAPI service for curve-aware speed management.

Run:  uvicorn app.main:app --reload
Docs: http://127.0.0.1:8000/docs
"""
from __future__ import annotations
import json, os, time
from typing import List, Literal, Optional, Dict

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .curves import Curve, CurveIndex
from .engine import (PROFILES, CONDITION_FACTOR, SessionState, Telemetry, evaluate)
from .osm_fetch import fetch_curves_around
from .sos import router as sos_router
from .state import last_telemetry

CURVES_FILE = os.environ.get("CURVES_FILE",
                             os.path.join(os.path.dirname(__file__), "..", "data", "curves_sample.json"))
LOG_FILE = os.environ.get("INTERVENTION_LOG",
                          os.path.join(os.path.dirname(__file__), "..", "interventions.jsonl"))

app = FastAPI(title="Curve-Aware Speed Management API", version="0.1")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://road-safety-project-sable.vercel.app",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(sos_router)

index = CurveIndex.from_file(CURVES_FILE)
sessions: Dict[str, SessionState] = {}
recent_events: List[dict] = []


class TelemetryIn(BaseModel):
    device_id: str
    vehicle_type: Literal["bike", "car", "truck"]
    ts: float = Field(default_factory=time.time, description="unix seconds")
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    heading: float = Field(ge=0, le=360, description="direction of travel, deg, 0=north")
    speed_kmh: float = Field(ge=0, le=300)
    gps_accuracy_m: float = Field(default=5.0, ge=0)
    brake_pressed: bool = False
    throttle_pct: Optional[float] = Field(default=None, ge=0, le=100)
    override: bool = False
    condition: Literal["dry", "night", "wet", "fog"] = "dry"


class CurveIn(BaseModel):
    id: str
    lat: float
    lon: float
    heading: float
    radius_m: float = Field(gt=0)
    length_m: float = Field(gt=0)
    confidence: float = Field(default=1.0, ge=0, le=1)
    name: str = ""


class FetchCurvesIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_m: int = Field(default=1500, ge=200, le=50000)


def _log(event: dict) -> None:
    recent_events.append(event)
    del recent_events[:-200]
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(event) + "\n")


@app.get("/health")
def health():
    demo = any(not c.id.startswith("live_") for c in index.curves)
    return {"status": "ok", "curves_loaded": len(index.curves),
            "active_sessions": len(sessions), "demo_data": demo}


@app.post("/speed/evaluate")
def speed_evaluate(body: TelemetryIn):
    """Call once per GPS tick (about 1-5 Hz). Returns what the vehicle must do now."""
    state = sessions.setdefault(body.device_id, SessionState())
    decision = evaluate(state, Telemetry(**body.model_dump()), index)
    last_telemetry[body.device_id] = {**body.model_dump(), "level_name": decision.level_name,
                                      "curve_id": decision.curve_id, "seen_at": time.time()}
    if decision.event:
        _log({"ts": body.ts, "device_id": body.device_id, "vehicle": body.vehicle_type,
              "event": decision.event, "curve_id": decision.curve_id,
              "speed_kmh": body.speed_kmh, "safe_speed_kmh": decision.safe_speed_kmh,
              "lat": body.lat, "lon": body.lon, "reason": decision.reason})
    return decision.to_dict()


@app.post("/speed/reset/{device_id}")
def reset_session(device_id: str):
    sessions.pop(device_id, None)
    return {"reset": device_id}


@app.get("/curves")
def get_curves():
    return [c.__dict__ for c in index.curves]


@app.put("/curves")
def replace_curves(curves: List[CurveIn]):
    """Load the output of the road-geometry pipeline."""
    index.replace([Curve(**c.model_dump()) for c in curves])
    return {"curves_loaded": len(index.curves)}


@app.post("/curves/fetch")
def fetch_curves(body: FetchCurvesIn):
    """Fetch real OpenStreetMap curves around any (lat, lon) and load them into memory."""
    raw_curves = fetch_curves_around(body.lat, body.lon, body.radius_m)
    index.replace([Curve(**c) for c in raw_curves])
    return {"curves_loaded": len(index.curves), "curves": raw_curves}


@app.get("/profiles")
def profiles():
    return {"vehicles": {k: v.__dict__ for k, v in PROFILES.items()},
            "condition_factor": CONDITION_FACTOR}


@app.get("/interventions")
def interventions(limit: int = 50):
    """Recent auto-slow starts/ends and driver overrides (audit trail)."""
    return recent_events[-limit:]


# Serve the front-ends from the same server (one terminal, one port, no CORS/port confusion):
#   http://127.0.0.1:8000/sos-app/                     phone SOS page
#   http://127.0.0.1:8000/demo/sos-dashboard.html      control-room dashboard
#   http://127.0.0.1:8000/demo/                        speed demo
_ROOT = os.path.join(os.path.dirname(__file__), "..")
for _mount, _folder in (("/sos-app", "sos"), ("/demo", "demo")):
    _path = os.path.join(_ROOT, _folder)
    if os.path.isdir(_path):
        app.mount(_mount, StaticFiles(directory=_path, html=True), name=_folder)


@app.get("/", include_in_schema=False)
def home():
    """Landing page linking the speed website, SOS app, dashboard and API docs."""
    return FileResponse(os.path.join(_ROOT, "index.html"))
