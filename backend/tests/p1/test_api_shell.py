from fastapi.testclient import TestClient

from app.api import routes_agent, routes_data, routes_plan
from app.api.main import app


def test_health_endpoint() -> None:
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_three_owner_routers_exist_with_api_prefix() -> None:
    assert routes_data.router.prefix == "/api"
    assert routes_plan.router.prefix == "/api"
    assert routes_agent.router.prefix == "/api"


def test_governance_routes_are_mounted_under_api(tmp_path, monkeypatch) -> None:
    paths = set(app.openapi()["paths"])
    assert {
        "/api/overrides/{override_id}/review",
        "/api/snapshots",
        "/api/decisions",
        "/api/audit",
        "/api/export/{portfolio_id}.csv",
    } <= paths

    monkeypatch.setenv("SCHOOLIMPACT_APP_DB", str(tmp_path / "app.sqlite"))
    response = TestClient(app).get("/api/snapshots")
    assert response.status_code == 200
    assert any(snapshot["id"] == "snap-raw" for snapshot in response.json())
