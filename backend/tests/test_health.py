"""Tests for the backend health endpoint."""

from fastapi.testclient import TestClient


def test_health_endpoint_returns_service_status(client: TestClient) -> None:
    """GET /api/v1/health returns HTTP 200 and expected JSON structure."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200

    payload = response.json()
    assert payload["service"] == "MRKT"
    assert payload["status"] in {"ok", "degraded"}
    assert "timestamp" in payload
    assert "checks" in payload
    assert set(payload["checks"].keys()) == {"database", "redis"}
    assert payload["checks"]["database"] in {"ok", "unavailable"}
    assert payload["checks"]["redis"] in {"ok", "unavailable"}


def test_health_endpoint_cors_header_for_local_angular(client: TestClient) -> None:
    """CORS headers allow local Angular dev origin http://localhost:4200."""
    response = client.get(
        "/api/v1/health",
        headers={"Origin": "http://localhost:4200"},
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:4200"
