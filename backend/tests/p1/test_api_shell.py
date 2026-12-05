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
