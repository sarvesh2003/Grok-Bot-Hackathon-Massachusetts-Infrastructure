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


def _fake_data(monkeypatch, ids=None, error=False):
    import sys
    import types
    fake = types.ModuleType("app.data")

    def planning_building_ids():
        if error:
            raise RuntimeError("schools.sqlite not found")
        return ids

    fake.planning_building_ids = planning_building_ids
    monkeypatch.setitem(sys.modules, "app.data", fake)


def test_planning_ids_use_data_module_when_ids_overlap(rng, monkeypatch):
    opts = make_instance(rng, 3)  # T-000..T-002
    _fake_data(monkeypatch, ["T-000", "T-001", "T-002", "T-009"])
    assert portfolio_service._planning_ids(opts) == ["T-000", "T-001", "T-002", "T-009"]


def test_planning_ids_fall_back_to_options_when_no_overlap(rng, monkeypatch):
    opts = make_instance(rng, 3)
    _fake_data(monkeypatch, ["BPS-123", "BPS-124"])
    assert portfolio_service._planning_ids(opts) == ["T-000", "T-001", "T-002"]


def test_planning_ids_fall_back_when_database_unavailable(rng, monkeypatch):
    opts = make_instance(rng, 2)
    _fake_data(monkeypatch, error=True)
    assert portfolio_service._planning_ids(opts) == ["T-000", "T-001"]
