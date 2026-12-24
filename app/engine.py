"""Speed-management decision engine (pure logic, no web code).

Per telemetry tick it decides: CLEAR / ADVISORY / WARNING / URGENT / INTERVENE,
and whether to command an automatic speed limit.

Safety principles baked in:
  * Warn first. Auto-slow only if the driver is NOT responding after a grace time
    (or physically cannot slow comfortably any more).
  * Never intervene on low-confidence data (bad GPS, uncertain curve geometry).
  * Gentle, rate-limited deceleration, per vehicle type. Bikes: throttle limiting
    only (no auto-braking, which can destabilise a leaning bike).
  * Driver can always override. Braking/closing throttle is always honoured.
  * Brake lights + hazards turn on during intervention to warn traffic behind.
  * Honest about limits: if the needed slowdown exceeds what auto-slow may do,
    the decision says so and tells the driver to brake.
"""
from __future__ import annotations
import math
from dataclasses import dataclass, asdict
from enum import IntEnum
from typing import Optional, Dict, Any

from .curves import Curve, CurveIndex

KMH = 3.6


class Level(IntEnum):
    CLEAR = 0
    ADVISORY = 1
    WARNING = 2
    URGENT = 3
    INTERVENE = 4


@dataclass(frozen=True)
class Profile:
    name: str
    a_lat: float          # max comfortable lateral accel on dry road, m/s^2
    comfort_decel: float  # normal braking the driver can do easily, m/s^2
    hard_decel: float     # firm braking; above this we call it INTERVENE level
    max_auto_decel: float # the most the SYSTEM is allowed to slow the vehicle
    method: str           # how auto-slow is applied
    lookahead_s: float    # how far ahead (in seconds of travel) we look
    grace_s: float        # unresponsive time allowed before auto-slow


PROFILES: Dict[str, Profile] = {
    # a_lat for trucks is low: high centre of gravity -> rollover risk.
    "bike":  Profile("bike",  2.5, 1.5, 3.0, 1.2, "throttle_limit",          15, 1.5),
    "car":   Profile("car",   3.0, 2.0, 4.0, 2.5, "throttle_and_brake",      15, 1.5),
    "truck": Profile("truck", 1.8, 1.2, 2.5, 1.8, "throttle_and_retarder",   18, 1.5),
}
# Multiplies a_lat. Grip / visibility reduction.
CONDITION_FACTOR = {"dry": 1.0, "night": 0.9, "wet": 0.7, "fog": 0.65}

MIN_GPS_ACCURACY_M = 15.0
MIN_CURVE_CONFIDENCE = 0.7
TARGET_MARGIN = 1.05       # aim for 5% above safe speed at curve entry
MIN_SPEED_KMH = 5.0        # ignore GPS heading when nearly stopped


def safe_speed_ms(radius_m: float, prof: Profile, condition: str = "dry") -> float:
    return math.sqrt(prof.a_lat * CONDITION_FACTOR[condition] * radius_m)


@dataclass
class Telemetry:
    device_id: str
    vehicle_type: str
    ts: float                  # seconds
    lat: float
    lon: float
    heading: float
    speed_kmh: float
    gps_accuracy_m: float = 5.0
    brake_pressed: bool = False
    throttle_pct: Optional[float] = None
    override: bool = False
    condition: str = "dry"


@dataclass
class SessionState:
    last_ts: Optional[float] = None
    last_speed: Optional[float] = None
    measured_decel: float = 0.0
    level: Level = Level.CLEAR
    unresponsive_since: Optional[float] = None
    intervening: bool = False
    intervention_curve: Optional[str] = None
    overridden_curve: Optional[str] = None


@dataclass
class Decision:
    level: int = 0
    level_name: str = "CLEAR"
    action: str = "none"              # none | warn | limit_speed
    curve_id: Optional[str] = None
    distance_m: Optional[float] = None
    curve_radius_m: Optional[float] = None
    safe_speed_kmh: Optional[float] = None
    needed_decel: float = 0.0
    speed_cap_kmh: Optional[float] = None
    decel_cmd: float = 0.0
    method: Optional[str] = None
    reachable: bool = True
    haptic_hz: float = 0.0            # 0 = off, 10 = continuous
    led: str = "off"
    brake_light: bool = False
    hazard: bool = False
    driver_responding: bool = True
    reason: str = ""
    event: Optional[str] = None       # intervention_start | intervention_end | override

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_ALERT = {  # level -> (haptic Hz, LED)
    Level.CLEAR: (0, "off"), Level.ADVISORY: (1, "amber"), Level.WARNING: (4, "amber"),
    Level.URGENT: (10, "red"), Level.INTERVENE: (10, "red_flash"),
}


def _raw_level(needed: float, p: Profile) -> Level:
    if needed <= 0.05:
        return Level.CLEAR
    if needed <= 0.5 * p.comfort_decel:
        return Level.ADVISORY
    if needed <= p.comfort_decel:
        return Level.WARNING
    if needed <= p.hard_decel:
        return Level.URGENT
    return Level.INTERVENE


def evaluate(state: SessionState, t: Telemetry, index: CurveIndex) -> Decision:
    prof = PROFILES[t.vehicle_type]
    v = t.speed_kmh / KMH

    # Measured deceleration (smoothed): the ground truth for "is the driver slowing?"
    if state.last_ts is not None and t.ts > state.last_ts:
        inst = (state.last_speed - v) / (t.ts - state.last_ts)
        state.measured_decel = 0.6 * state.measured_decel + 0.4 * inst
    state.last_ts, state.last_speed = t.ts, v

    d_out = Decision()

    def clear(reason="no curve ahead"):
        ev = "intervention_end" if state.intervening else None
        state.intervening, state.intervention_curve = False, None
        state.unresponsive_since = None
        state.level = Level(max(0, state.level - 1))
        d_out.level, d_out.level_name = int(state.level), state.level.name
        d_out.haptic_hz, d_out.led = _ALERT[state.level]
        d_out.reason, d_out.event = reason, ev
        return d_out

    if v * KMH < MIN_SPEED_KMH:
        return clear("vehicle nearly stopped")

    # ---- find the most demanding curve ahead --------------------------------
    lookahead = min(1000.0, max(250.0, v * prof.lookahead_s))
    worst = None
    for curve, along in index.ahead(t.lat, t.lon, t.heading, lookahead):
        vs = safe_speed_ms(curve.radius_m, prof, t.condition)
        d = max(along, 1.0) if along >= 0 else max(curve.length_m + along, 10.0)
        needed = max(0.0, (v * v - vs * vs) / (2 * d))
        if worst is None or needed > worst[0]:
            worst = (needed, curve, vs, d)
    if worst is None:
        state.overridden_curve = None
        return clear()
    needed, curve, vs, d = worst

    # ---- override: driver explicitly takes control for this curve ------------
    if t.override:
        state.overridden_curve = curve.id
    if state.overridden_curve == curve.id:
        res = clear("driver override for this curve")
        if t.override:
            res.event = "override"
        return res

    # ---- alert level (with hysteresis: drop one step at a time) --------------
    raw = _raw_level(needed, prof)
    level = raw if raw >= state.level else Level(max(raw, state.level - 1))
    state.level = level
    d_out.level, d_out.level_name = int(level), level.name
    d_out.haptic_hz, d_out.led = _ALERT[level]
    d_out.curve_id, d_out.distance_m = curve.id, round(d, 1)
    d_out.curve_radius_m, d_out.safe_speed_kmh = curve.radius_m, round(vs * KMH, 1)
    d_out.needed_decel = round(needed, 2)
    d_out.method = prof.method

    if needed <= 0.05:
        was = state.intervening
        state.intervening, state.intervention_curve = False, None
        res = clear_with(d_out, state, "speed is safe for the curve ahead")
        res.event = "intervention_end" if was else None
        return res

    # ---- is the driver responding? ------------------------------------------
    m = state.measured_decel
    responding = m >= max(0.6 * needed, 0.3) or (t.brake_pressed and m >= 0.4 * needed)
    d_out.driver_responding = responding
    if level >= Level.WARNING and not responding:
        if state.unresponsive_since is None:
            state.unresponsive_since = t.ts
    elif not state.intervening:
        state.unresponsive_since = None

    # ---- decide on automatic intervention -----------------------------------
    confident = (t.gps_accuracy_m <= MIN_GPS_ACCURACY_M
                 and curve.confidence >= MIN_CURVE_CONFIDENCE)
    waited = (state.unresponsive_since is not None
              and t.ts - state.unresponsive_since >= prof.grace_s)
    trigger = (not responding) and (waited or level == Level.INTERVENE)

    if state.intervening and state.intervention_curve == curve.id:
        keep = v > vs * TARGET_MARGIN + 0.5          # until ~target speed reached
        trigger = keep and confident
        if not keep:
            res = clear_with(d_out, state, "target speed reached, control returned")
            res.event = "intervention_end"
            state.intervening, state.intervention_curve = False, None
            state.unresponsive_since = None
            return res

    if trigger and confident:
        if not state.intervening:
            d_out.event = "intervention_start"
        state.intervening, state.intervention_curve = True, curve.id
        target = vs * TARGET_MARGIN
        cmd = min(max(needed * 1.15, 0.8), prof.max_auto_decel)
        d_out.action = "limit_speed"
        d_out.decel_cmd = round(cmd, 2)
        d_out.speed_cap_kmh = round(max(target, v - cmd * 1.0) * KMH, 1)
        d_out.brake_light = d_out.hazard = True
        d_out.reachable = needed <= prof.max_auto_decel * 1.05
        d_out.reason = (f"driver not responding: easing {prof.name} to "
                        f"{round(target * KMH)} km/h via {prof.method}")
        if not d_out.reachable:
            d_out.reason += "; auto-slow alone cannot be enough - DRIVER MUST BRAKE"
    else:
        d_out.action = "warn"
        d_out.reason = f"approaching curve too fast ({d_out.level_name.lower()})"
        if trigger and not confident:
            d_out.reason += "; auto-slow withheld (low GPS/curve confidence)"
    return d_out


def clear_with(d: Decision, state: SessionState, reason: str) -> Decision:
    d.reason, d.action = reason, "none"
    state.unresponsive_since = None
    return d