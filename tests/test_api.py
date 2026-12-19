import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(scope="module")
def client():
    # "with" runs the app's lifespan, which creates tables and seeds sources.
    with TestClient(app) as c:
        yield c

def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["app"] == "HackRadar"


def test_stats_endpoint(client):
    resp = client.get("/api/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert "total_events" in data
    assert "active_sources" in data


def test_sources_endpoint(client):
    resp = client.get("/api/sources")
    assert resp.status_code == 200
    sources = resp.json()
    assert isinstance(sources, list)
    names = [s["name"] for s in sources]
    assert "devfolio" in names
    assert "unstop" in names
    # Tathva is retired: still listed, but switched off
    tathva = next(s for s in sources if s["name"] == "tathva")
    assert tathva["enabled"] is False


def test_events_endpoint(client):
    resp = client.get("/api/events?limit=5")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "total" in data


def test_dashboard_ui(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "HackRadar" in resp.text
