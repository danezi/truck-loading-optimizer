"""Tests for the API health endpoint."""

from fastapi.testclient import TestClient

from tlo_api import __version__
from tlo_api.main import create_app


def test_health_reports_ok_and_components() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert len(body["components"]) == 2


def test_unknown_route_returns_404() -> None:
    client = TestClient(create_app())
    assert client.get("/does-not-exist").status_code == 404
