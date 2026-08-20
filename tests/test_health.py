"""Additive health-check tests: features.sse present, existing fields intact."""
from fastapi.testclient import TestClient

from aegis.web.server import app


def test_health_features_additive():
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        data = r.json()
        assert data["ok"] is True
        assert "llm" in data and "model" in data      # existing fields intact
        assert isinstance(data["features"], dict)
        assert "sse" in data["features"]
        assert isinstance(data["features"]["sse"], bool)
