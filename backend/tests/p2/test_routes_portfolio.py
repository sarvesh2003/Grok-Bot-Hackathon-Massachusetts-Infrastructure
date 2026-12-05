import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import routes_plan
from app.optimizer import portfolio_service
from p2_helpers import make_instance


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(routes_plan.router)
    return TestClient(app)


BODY = {"snapshot_id": "snap-raw", "budget_usd": 300e6, "weights": {"severity": 1, "life_safety": 2, "hvac": 1.5}}


def test_portfolio_endpoint_solves_and_stores(client, rng, monkeypatch):
    opts = make_instance(rng, 15)
    monkeypatch.setattr(portfolio_service, "_load_options", lambda sid: opts)
    r = client.post("/api/portfolio", json=BODY)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["solver_status"] == "optimal"
    assert data["spend_usd"] <= 300e6
    assert portfolio_service.get_portfolio(data["id"]).id == data["id"]
    assert portfolio_service.get_run(data["id"]).check.ok


def test_portfolio_endpoint_reports_infeasible(client, rng, monkeypatch):
    opts = make_instance(rng, 15)
    monkeypatch.setattr(portfolio_service, "_load_options", lambda sid: opts)
    r = client.post("/api/portfolio", json={**BODY, "budget_usd": 1})
    assert r.status_code == 200
    assert r.json()["solver_status"] == "infeasible" and r.json()["selected"] == []


def test_unknown_weight_rejected(client, rng, monkeypatch):
    monkeypatch.setattr(portfolio_service, "_load_options", lambda sid: make_instance(rng, 2))
    r = client.post("/api/portfolio", json={**BODY, "weights": {"vibes": 1}})
    assert r.status_code == 422


def test_missing_options_builder_is_503_not_a_fixture(client, monkeypatch):
    def boom(sid):
        raise portfolio_service.ServiceUnavailable("options builder (app.optimizer.options) is not merged yet")
    monkeypatch.setattr(portfolio_service, "_load_options", boom)
    r = client.post("/api/portfolio", json=BODY)
    assert r.status_code == 503 and "not merged" in r.json()["detail"]
