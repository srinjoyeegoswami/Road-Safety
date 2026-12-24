import os
from app.curves import CurveIndex
from app.engine import (SessionState, Telemetry, evaluate, safe_speed_ms, PROFILES, KMH)

IDX = CurveIndex.from_file(os.path.join(os.path.dirname(__file__), "..", "data", "curves_sample.json"))
C3 = next(c for c in IDX.curves if c.id == "C3")
M = 111320.0


def tick(st, veh, t, dist_m, kmh, **kw):
    lat = C3.lat - dist_m / M
    return evaluate(st, Telemetry("d", veh, t, lat, C3.lon, 0.0, kmh, **kw), IDX)


def test_safe_speed_formula():
    p = PROFILES["car"]
    assert abs(safe_speed_ms(100, p) - (3.0 * 100) ** 0.5) < 1e-9


def test_truck_safe_speed_lower_than_car_and_wet_lower_than_dry():
    assert safe_speed_ms(35, PROFILES["truck"]) < safe_speed_ms(35, PROFILES["car"])
    assert safe_speed_ms(35, PROFILES["car"], "wet") < safe_speed_ms(35, PROFILES["car"])


def test_safe_speed_gives_no_alert():
    st = SessionState()
    d = tick(st, "car", 0, 200, 30)
    assert d.level == 0 and d.action == "none"


def test_wrong_direction_ignored():
    st = SessionState()
    lat = C3.lat - 150 / M
    d = evaluate(st, Telemetry("d", "car", 0, lat, C3.lon, 180.0, 90), IDX)  # heading south
    assert d.curve_id is None


def test_unresponsive_driver_gets_warning_then_auto_slow():
    st, t, dist, v, saw_limit = SessionState(), 0.0, 230.0, 90.0, False
    while dist > 5:
        d = tick(st, "car", t, dist, v)
        if d.action == "limit_speed":
            saw_limit = True
            assert d.brake_light and d.hazard and d.decel_cmd <= PROFILES["car"].max_auto_decel
            v = max(v - d.decel_cmd * 0.2 * KMH, 0)
        dist -= v / KMH * 0.2
        t += 0.2
    assert saw_limit


def test_responsive_driver_not_intervened():
    st, t, dist, v = SessionState(), 0.0, 230.0, 90.0
    while dist > 5:
        d = tick(st, "car", t, dist, v, brake_pressed=t > 1.0)
        assert d.action != "limit_speed"
        if t > 1.0 and v > 36:
            v -= 2.2 * 0.2 * KMH
        dist -= v / KMH * 0.2
        t += 0.2


def test_low_gps_confidence_withholds_auto_slow():
    st, t, dist, v = SessionState(), 0.0, 230.0, 90.0
    while dist > 5:
        d = tick(st, "car", t, dist, v, gps_accuracy_m=50)
        assert d.action != "limit_speed"
        dist -= v / KMH * 0.2
        t += 0.2


def test_override_cancels_intervention():
    st, t, dist, v = SessionState(), 0.0, 230.0, 90.0
    while dist > 5:
        d = tick(st, "car", t, dist, v, override=t > 3.0)
        if t > 3.0:
            assert d.action != "limit_speed"
        dist -= v / KMH * 0.2
        t += 0.2
