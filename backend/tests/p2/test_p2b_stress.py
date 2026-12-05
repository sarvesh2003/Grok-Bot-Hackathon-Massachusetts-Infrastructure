"""P2-B: POST /api/stress with P2-A's real MILP + checker on fixture profiles (sources stubbed)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.contracts import BuildingProfile, CostScenario, OptionKind
from app.optimizer import calculations, portfolio_service, scenarios, sources
from app.optimizer.options import CostOptionRow, build_options
from app.optimizer.stress import stress_cost

FIX = Path(__file__).resolve().parents[3] / "fixtures"
NAMES = {
    "repair": "Repair: Poor/Critical systems only",
    "renovate": "Renovate in place",
    "add_renovate": "Addition / renovation",
    "replace": "Replace (new building)",
}


def load(name):
    return json.loads((FIX / name).read_text())


@pytest.fixture
def client(monkeypatch):
    profiles = [BuildingProfile(**p) for p in load("building_profiles.json")]
    rows = [
        CostOptionRow(p.building_id, NAMES[o["option"]], o["cost_low"], o["cost_high"])
        for o in load("investment_options_BPS-124_raw.json")
        for p in profiles
    ]
    monkeypatch.setattr(sources, "planning_profiles", lambda: profiles)
    monkeypatch.setattr(sources, "cost_option_rows", lambda: rows)
    monkeypatch.setattr(sources, "snapshot_overrides", lambda s: [])
    monkeypatch.setattr(sources, "overrides_note", lambda s: None)
    monkeypatch.setattr(scenarios, "_portfolio_service", lambda: portfolio_service)
    calculations.clear()
    from app.api.main import app

    return TestClient(app), build_options(profiles, rows)


def plan(c, budget, **extra):
    r = c.post("/api/portfolio", json={"snapshot_id": "snap-raw", "weights": {"severity": 1}, "budget_usd": budget, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_stress_shortfall_and_replan(client):
    c, opts = client
    idx = {(o.building_id, o.option): o for o in opts}
    base = plan(c, 60_000_000)
    r = c.post("/api/stress", json={"portfolio_id": base["id"]})
    assert r.status_code == 200, r.text
    body = r.json()
    at_high = sum(idx[(s["building_id"], OptionKind(s["option"]))].cost_high for s in base["selected"])
    assert body["original_spend_at_stress_usd"] == pytest.approx(at_high)
    assert body["shortfall_usd"] == pytest.approx(max(0.0, at_high - 60_000_000))
    assert body["cost_scenario"] == "high" and body["msba_rate"] == 0 and body["label"] == "DERIVED"
    res = body["result"]
    assert res["request"]["cost_scenario"] == "high" and res["solver_status"] == "optimal"
    assert res["spend_usd"] <= 60_000_000 + 1e-6
    assert body["comparison"]["base_id"] == base["id"] and body["comparison"]["alt_id"] == res["id"]
    calc = c.get(f"/api/calculations/{body['calculation_id']}").json()
    assert calc["value"] == pytest.approx(body["shortfall_usd"]) and calc["verified"]


def test_no_shortfall_when_plan_still_fits(client):
    c, _ = client
    base = plan(c, 10_000_000_000)  # everything fits even at high cost
    body = c.post("/api/stress", json={"portfolio_id": base["id"]}).json()
    assert body["shortfall_usd"] == 0
    assert body["original_spend_at_stress_usd"] > body["original_spend_usd"]


def test_stress_infeasible_reported_not_relaxed(client):
    c, opts = client
    idx = {(o.building_id, o.option): o for o in opts}
    # A budget that covers the mandatory needs at mid cost but not at high cost.
    budget = (min_feasible_budget(c, "mid") + min_feasible_budget(c, "high")) / 2
    base = plan(c, budget)
    assert base["solver_status"] == "optimal"
    body = c.post("/api/stress", json={"portfolio_id": base["id"]}).json()
    assert body["result"]["solver_status"] == "infeasible" and body["comparison"] is None
    assert "budget" in body["note"]
    at_high = sum(idx[(s["building_id"], OptionKind(s["option"]))].cost_high for s in base["selected"])
    assert body["shortfall_usd"] == pytest.approx(at_high - budget) and body["shortfall_usd"] > 0


def min_feasible_budget(c, scenario):
    lo, hi = 0.0, 1e10
    for _ in range(40):
        mid = (lo + hi) / 2
        r = c.post("/api/portfolio", json={"snapshot_id": "snap-raw", "weights": {"severity": 1}, "budget_usd": mid,
                                           "cost_scenario": scenario}).json()
        lo, hi = (lo, mid) if r["solver_status"] == "optimal" else (mid, hi)
    return hi


def test_stress_of_infeasible_plan_is_400(client):
    c, _ = client
    base = plan(c, 1_000_000)
    assert base["solver_status"] == "infeasible"
    assert c.post("/api/stress", json={"portfolio_id": base["id"]}).status_code == 400


def test_msba_reduces_non_repair_only(client):
    _, opts = client
    rep = next(o for o in opts if o.option == OptionKind.REPAIR)
    ren = next(o for o in opts if o.option == OptionKind.RENOVATE and not o.provisional)
    assert stress_cost(rep, CostScenario.HIGH, 0.55) == rep.cost_high
    assert stress_cost(ren, CostScenario.HIGH, 0.55) == pytest.approx(ren.cost_high * 0.45)


@pytest.mark.parametrize("body,code", [({"portfolio_id": "nope"}, 404), ({"portfolio_id": "x", "msba_rate": 1.5}, 400)])
def test_stress_bad_input(client, body, code):
    c, _ = client
    if code == 400:
        body["portfolio_id"] = plan(c, 60_000_000)["id"]
    assert c.post("/api/stress", json=body).status_code == code
