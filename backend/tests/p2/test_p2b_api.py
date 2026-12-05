"""P2-B endpoints and services, with Person 1 sources and P2-A's portfolio service stubbed."""

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.contracts import (
    BuildingProfile,
    OptionKind,
    OverrideProposal,
    PortfolioRequest,
    PortfolioResult,
    Selection,
    SolverStatus,
)
from app.optimizer import api, calculations, scenarios, sources
from app.optimizer.options import CostOptionRow, get_options

FIX = Path(__file__).resolve().parents[3] / "fixtures"
NAMES = {
    "repair": "Repair: Poor/Critical systems only",
    "renovate": "Renovate in place",
    "add_renovate": "Addition / renovation",
    "replace": "Replace (new building)",
}


def load(name):
    return json.loads((FIX / name).read_text())


class FakePortfolios:
    """Stand-in for P2-A's portfolio_service: picks every forced item, else repair everywhere."""

    def __init__(self):
        self.store: dict[str, PortfolioResult] = {}
        self.infeasible = False

    def get_portfolio(self, pid):
        return self.store[pid]

    def run_portfolio(self, req: PortfolioRequest):
        pid = f"pf-{len(self.store)}"
        if self.infeasible:
            r = PortfolioResult(id=pid, request=req, solver_status=SolverStatus.INFEASIBLE, selected=[],
                                deferred_building_ids=[], spend_usd=0, benefit=0, needs_covered=0, needs_deferred=0,
                                infeasible_reason="budget: forced items cost more than budget_usd")
        else:
            opts = {(o.building_id, o.option): o for o in get_options(req.snapshot_id)}
            forced = dict(req.forced)
            sel = []
            for (b, k), o in sorted(opts.items()):
                if k == forced.get(b, OptionKind.REPAIR) and not o.provisional:
                    sel.append(Selection(building_id=b, option=k, cost_usd=o.cost_mid, benefit=len(o.scope_systems),
                                         scope_systems=o.scope_systems))
            r = PortfolioResult(id=pid, request=req, solver_status=SolverStatus.OPTIMAL, selected=sel,
                                deferred_building_ids=[], spend_usd=sum(s.cost_usd for s in sel),
                                benefit=sum(s.benefit for s in sel), needs_covered=0, needs_deferred=0)
        self.store[pid] = r
        return r


@pytest.fixture
def env(monkeypatch):
    profiles = [BuildingProfile(**p) for p in load("building_profiles.json") if p["building_id"] in ("BPS-124", "BPS-058")]
    rows = []
    for o in load("investment_options_BPS-124_raw.json"):
        for bid in ("BPS-124", "BPS-058"):
            rows.append(CostOptionRow(bid, NAMES[o["option"]], o["cost_low"], o["cost_high"]))
    ovr = OverrideProposal(**load("override_accepted_techboston.json"))
    monkeypatch.setattr(sources, "planning_profiles", lambda: profiles)
    monkeypatch.setattr(sources, "cost_option_rows", lambda: rows)
    monkeypatch.setattr(sources, "snapshot_overrides", lambda s: [ovr] if s == "snap-rev-1" else [])
    fake = FakePortfolios()
    monkeypatch.setattr(scenarios, "_portfolio_service", lambda: fake)
    calculations.clear()
    app = FastAPI()
    app.include_router(api.router, prefix="/api")
    return TestClient(app), fake


def test_options_endpoint(env):
    client, _ = env
    r = client.get("/api/options", params={"snapshot_id": "snap-rev-1", "building_id": "BPS-124"})
    assert r.status_code == 200
    rep = r.json()[0]
    assert rep["option"] == "repair" and "Boiler / heating plant" in rep["scope_systems"]
    assert client.get("/api/options", params={"snapshot_id": "snap-raw", "building_id": "BPS-999"}).status_code == 404
    calc = client.get("/api/calculations/calc-option-snap-rev-1-BPS-124-repair-mid").json()
    assert calc["value"] == rep["cost_mid"] and calc["verified"]


def test_compare_endpoint_techboston(env):
    client, fake = env
    raw = fake.run_portfolio(PortfolioRequest(snapshot_id="snap-raw", weights={}))
    rev = fake.run_portfolio(PortfolioRequest(snapshot_id="snap-rev-1", weights={}))
    r = client.post("/api/compare", json={"base_id": raw.id, "alt_id": rev.id})
    assert r.status_code == 200
    sc = r.json()["scope_changes"]
    assert len(sc) == 1 and sc[0]["building_id"] == "BPS-124" and sc[0]["delta_line_usd"] == 3_904_000
    calc = client.get(f"/api/calculations/calc-scope-{rev.id}-BPS-124-boiler-heating-plant").json()
    assert calc["value"] == 3_904_000 and calc["verified"]
    assert client.post("/api/compare", json={"base_id": "nope", "alt_id": rev.id}).status_code == 404


def test_counterfactual_forces_option(env):
    client, fake = env
    base = fake.run_portfolio(PortfolioRequest(snapshot_id="snap-raw", weights={}))
    r = client.post("/api/counterfactual", json={"portfolio_id": base.id, "forced": [["BPS-058", "replace"]]})
    assert r.status_code == 200
    body = r.json()
    assert ["BPS-058", "replace"] in body["result"]["request"]["forced"]
    assert any(s["building_id"] == "BPS-058" and s["option"] == "replace" for s in body["result"]["selected"])
    assert body["comparison"]["cost_delta_usd"] > 0


def test_counterfactual_infeasible_is_reported(env):
    client, fake = env
    base = fake.run_portfolio(PortfolioRequest(snapshot_id="snap-raw", weights={}))
    fake.infeasible = True
    body = client.post("/api/counterfactual", json={"portfolio_id": base.id, "forced": [["BPS-058", "replace"]]}).json()
    assert body["result"]["solver_status"] == "infeasible" and body["comparison"] is None
    assert "budget" in body["note"]


@pytest.mark.parametrize("forced", [[["BPS-999", "repair"]], [], [["BPS-058", "repair"], ["BPS-058", "replace"]]])
def test_counterfactual_bad_input_400(env, forced):
    client, fake = env
    base = fake.run_portfolio(PortfolioRequest(snapshot_id="snap-raw", weights={}))
    assert client.post("/api/counterfactual", json={"portfolio_id": base.id, "forced": forced}).status_code == 400


def test_data_unavailable_is_503_not_fixture(monkeypatch):
    def boom():
        raise sources.DataUnavailable("data module not merged")

    monkeypatch.setattr(sources, "planning_profiles", boom)
    app = FastAPI()
    app.include_router(api.router, prefix="/api")
    r = TestClient(app).get("/api/options", params={"snapshot_id": "snap-raw"})
    assert r.status_code == 503 and "not merged" in r.json()["detail"]
