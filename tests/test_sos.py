from fastapi.testclient import TestClient
from app.main import app
from app import sos

client = TestClient(app)


def _no_police(monkeypatch):
    monkeypatch.setattr(sos, "nearest_police", lambda lat, lon, radius_m=10000: {"name": "Test PS", "lat": lat, "lon": lon, "distance_km": 1.2, "phone": None})
    monkeypatch.setattr(sos, "_persist", lambda a: None)


def test_crash_alert_created_with_maps_link_and_police(monkeypatch):
    _no_police(monkeypatch)
    r = client.post("/sos", json={"device_id": "b1", "trigger": "crash", "lat": 22.5, "lon": 88.3, "speed_kmh": 62})
    assert r.status_code == 200
    a = r.json()
    assert a["status"] == "new" and a["trigger"] == "crash"
    assert "22.5,88.3" in a["maps_link"]
    assert a["nearest_police"]["name"] == "Test PS"
    assert a["emergency_number"] == "112"


def test_alert_without_gps_still_accepted(monkeypatch):
    _no_police(monkeypatch)
    a = client.post("/sos", json={"device_id": "b2", "trigger": "manual"}).json()
    assert a["maps_link"] is None and a["nearest_police"] is None


def test_list_and_status_flow(monkeypatch):
    _no_police(monkeypatch)
    a = client.post("/sos", json={"device_id": "b3", "trigger": "manual", "lat": 1, "lon": 2}).json()
    assert client.get("/sos/alerts").json()[0]["id"] == a["id"]
    r = client.post(f"/sos/{a['id']}/status", json={"status": "acknowledged"})
    assert r.json()["status"] == "acknowledged"
    assert client.get(f"/sos/{a['id']}").json()["status"] == "acknowledged"
    assert client.get("/sos/doesnotexist").status_code == 404


def test_test_trigger_skips_notifications(monkeypatch):
    _no_police(monkeypatch)
    a = client.post("/sos", json={"device_id": "t", "trigger": "test", "lat": 1, "lon": 2}).json()
    assert a["notifications"] == [] and a["nearest_police"] is None


def test_frontends_served_by_backend():
    assert client.get("/sos-app/").status_code == 200
    assert client.get("/demo/sos-dashboard.html").status_code == 200


def test_landing_page_served():
    r = client.get("/")
    assert r.status_code == 200 and "Road Safety System" in r.text


def test_sos_uses_speed_engine_context(monkeypatch):
    _no_police(monkeypatch)
    client.post("/speed/evaluate", json={"device_id": "ctx1", "vehicle_type": "bike", "lat": 22.6437,
                                         "lon": 88.4, "heading": 0, "speed_kmh": 70})
    a = client.post("/sos", json={"device_id": "ctx1", "trigger": "crash"}).json()
    assert a["vehicle_context"]["vehicle_type"] == "bike"
    assert a["speed_kmh"] == 70 and a["lat"] == 22.6437
    assert a["maps_link"] is not None
