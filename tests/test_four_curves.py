import pytest
from simulate import run, IDX, M_PER_DEG
from app.engine import SessionState, Telemetry, evaluate, PROFILES


def test_four_curves_loaded():
    assert len(IDX.curves) == 4


@pytest.mark.parametrize("vehicle", ["bike", "car", "truck"])
@pytest.mark.parametrize("curve", IDX.curves, ids=lambda c: c.id)
def test_unresponsive_driver_enters_curve_at_safe_speed(curve, vehicle):
    r = run(curve, vehicle)
    if r["start_kmh"] > 1.10 * r["safe_kmh"]:
        assert r["auto_slow"]   # clearly too fast: system must act
    assert r["entry_kmh"] <= 1.10 * r["safe_kmh"]


def test_grace_time_is_short():
    assert all(p.grace_s <= 2.0 for p in PROFILES.values())


def test_override_is_cleared_after_the_curve():
    st, c = SessionState(), IDX.curves[0]
    evaluate(st, Telemetry("d", "car", 0, c.lat - 100 / M_PER_DEG, c.lon, 0.0, 80, override=True), IDX)
    assert st.overridden_curve == c.id
    evaluate(st, Telemetry("d", "car", 1, c.lat - 5000 / M_PER_DEG, c.lon, 0.0, 80), IDX)
    assert st.overridden_curve is None
