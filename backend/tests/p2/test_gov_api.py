"""Governance routes end to end with P2 planning: accept -> snapshot -> plan -> compare -> approve -> export."""

import csv
import io
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import governance as gov
from app.api.routes_plan import router as plan_router
from app.contracts import BuildingProfile, OverrideProposal
from app.governance.api import router as gov_router
from app.optimizer import sources
from app.optimizer.options import CostOptionRow

FIX = Path(__file__).resolve().parents[3] / "fixtures"
NAMES = {
    "repair": "Repair: Poor/Critical systems only",
    "renovate": "Renovate in place",
    "add_renovate": "Addition / renovation",
    "replace": "Replace (new building)",
}


def load(name):
    return json.loads((FIX / name).read_text())


def make_client():
    app = FastAPI()
    app.include_router(plan_router)
    app.include_router(gov_router, prefix="/api")
    return TestClient(app)


@pytest.fixture(autouse=True)
def app_db(tmp_path, monkeypatch):
    monkeypatch.setenv("SCHOOLIMPACT_APP_DB", str(tmp_path / "app.sqlite"))


@pytest.fixture
def fixture_data(monkeypatch):
    profiles = [BuildingProfile(**p) for p in load("building_profiles.json")]
    rows = [CostOptionRow(p.building_id, NAMES[o["option"]], o["cost_low"], o["cost_high"])
            for o in load("investment_options_BPS-124_raw.json") for p in profiles]
    monkeypatch.setattr(sources, "planning_profiles", lambda: profiles)
    monkeypatch.setattr(sources, "cost_option_rows", lambda: rows)


@pytest.fixture
def real_data():
    try:
        sources.planning_profiles()
    except Exception as e:
        pytest.skip(f"real data not available: {e}")


def flow(c, budget):
    gov.register_proposal(OverrideProposal(**load("override_proposal_techboston.json")), actor="agent")
    r = c.post("/api/overrides/ovr-tb-boiler/review", json={"status": "accepted", "reviewer": "Dana Lee",
                                                            "review_reason": "Outage history matches; inspect."})
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    snap = c.post("/api/snapshots", json={"parent_id": "snap-raw", "created_by": "Dana Lee"}).json()
    assert snap["accepted_override_ids"] == ["ovr-tb-boiler"]
    opts = c.get("/api/options", params={"snapshot_id": snap["id"], "building_id": "BPS-124"}).json()
    rep = next(o for o in opts if o["option"] == "repair")
    assert "Boiler / heating plant" in rep["scope_systems"] and "OVERRIDES NOT APPLIED" not in rep["cost_basis"]
    plans = {}
    for sid in ("snap-raw", snap["id"]):
        r = c.post("/api/portfolio", json={"snapshot_id": sid, "weights": {"severity": 1}, "budget_usd": budget})
        assert r.status_code == 200, r.text
        plans[sid] = r.json()
    cmp = c.post("/api/compare", json={"base_id": plans["snap-raw"]["id"], "alt_id": plans[snap["id"]]["id"]}).json()
    return snap, plans, cmp


def check_tb(cmp):
    assert len(cmp["scope_changes"]) == 1
    ch = cmp["scope_changes"][0]
    assert ch["building_id"] == "BPS-124" and ch["delta_line_usd"] == 3_904_000 and ch["override_id"] == "ovr-tb-boiler"


def test_end_to_end_fixture_profiles(fixture_data):
    c = make_client()
    snap, plans, cmp = flow(c, 900_000_000)
    # Five buildings fit easily, so TechBoston may be funded with a $/sf option: the boiler is a
    # coverage change (delta 0 by design); the +3,904,000 line case is asserted on real data.
    assert len(cmp["scope_changes"]) == 1
    ch = cmp["scope_changes"][0]
    assert (ch["building_id"], ch["system"], ch["override_id"]) == ("BPS-124", "Boiler / heating plant", "ovr-tb-boiler")
    tb_opt = next(x["option"] for x in plans[snap["id"]]["selected"] if x["building_id"] == "BPS-124")
    assert ch["delta_line_usd"] == (3_904_000 if tb_opt == "repair" else 0)
    pid = plans[snap["id"]]["id"]

    # approval: human only, reason required, snapshot must match the plan
    bad = [{"approved_by": "agent", "reason": "ok"}, {"approved_by": "Dana Lee", "reason": ""}]
    for b in bad:
        assert c.post("/api/decisions", json={"portfolio_id": pid, "snapshot_id": snap["id"], **b}).status_code == 400
    assert c.post("/api/decisions", json={"portfolio_id": pid, "snapshot_id": "snap-raw", "approved_by": "Dana Lee",
                                          "reason": "x"}).status_code == 400
    assert c.post("/api/decisions", json={"portfolio_id": "nope", "snapshot_id": snap["id"], "approved_by": "Dana Lee",
                                          "reason": "x"}).status_code == 404
    d1 = c.post("/api/decisions", json={"portfolio_id": pid, "snapshot_id": snap["id"], "approved_by": "Dana Lee",
                                        "reason": "Committee vote 5-0"}).json()
    d2 = c.post("/api/decisions", json={"portfolio_id": pid, "snapshot_id": snap["id"], "approved_by": "Sam Ortiz",
                                        "reason": "Re-approved after typo fix"}).json()
    assert d1["supersedes_id"] is None and d2["supersedes_id"] == d1["id"]

    # export
    r = c.get(f"/api/export/{pid}.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    plan = plans[snap["id"]]
    assert len(rows) == len(plan["selected"]) + len(plan["deferred_building_ids"])
    tb = next(x for x in rows if x["building_id"] == "BPS-124")
    assert tb["status"] == "funded" and tb["accepted_override_ids"] == "ovr-tb-boiler" and tb["approved_by"] == "Sam Ortiz"
    assert all(x["cost_usd"] == "" for x in rows if x["status"] == "deferred")
    assert c.get("/api/export/nope.csv").status_code == 404

    # audit trail
    actions = [e["action"] for e in c.get("/api/audit").json()]
    for a in ("override.proposed", "override.accept", "snapshot.create", "plan.approve", "plan.supersede", "plan.export"):
        assert a in actions
    assert [e["actor"] for e in c.get("/api/audit", params={"target_id": "ovr-tb-boiler"}).json()] == ["Dana Lee", "agent"]


def test_review_route_errors(fixture_data):
    c = make_client()
    gov.register_proposal(OverrideProposal(**load("override_proposal_techboston.json")))
    url = "/api/overrides/ovr-tb-boiler/review"
    assert c.post(url, json={"status": "accepted", "reviewer": "mcp", "review_reason": "x"}).status_code == 400
    assert c.post(url, json={"status": "escalated", "reviewer": "Dana Lee", "review_reason": "x"}).status_code == 400
    assert c.post("/api/overrides/nope/review", json={"status": "accepted", "reviewer": "Dana Lee", "review_reason": "x"}).status_code == 404
    assert c.post(url, json={"status": "rejected", "reviewer": "Dana Lee", "review_reason": "no"}).status_code == 200
    assert c.post(url, json={"status": "accepted", "reviewer": "Dana Lee", "review_reason": "yes"}).status_code == 409
    dup = OverrideProposal(**load("override_proposal_techboston.json")).model_copy(update={"id": "ovr-dup"})
    gov.register_proposal(dup.model_copy(update={"id": "ovr-a"}))
    gov.register_proposal(dup)
    assert c.post("/api/overrides/ovr-a/review", json={"status": "accepted", "reviewer": "Dana Lee", "review_reason": "x"}).status_code == 200
    assert c.post("/api/overrides/ovr-dup/review", json={"status": "accepted", "reviewer": "Dana Lee", "review_reason": "x"}).status_code == 409
    assert c.post("/api/snapshots", json={"parent_id": "snap-missing"}).status_code == 404
    assert [s["id"] for s in c.get("/api/snapshots").json()] == ["snap-raw"]


def test_unknown_snapshot_is_404_and_422(fixture_data):
    c = make_client()
    assert c.get("/api/options", params={"snapshot_id": "snap-missing"}).status_code == 404
    r = c.post("/api/portfolio", json={"snapshot_id": "snap-missing", "weights": {"severity": 1}})
    assert r.status_code == 422 and "snap-missing" in r.json()["detail"]


def test_rejected_override_no_scope_change(fixture_data):
    c = make_client()
    gov.register_proposal(OverrideProposal(**load("override_proposal_techboston.json")))
    c.post("/api/overrides/ovr-tb-boiler/review", json={"status": "rejected", "reviewer": "Dana Lee", "review_reason": "no"})
    snap = c.post("/api/snapshots", json={}).json()
    assert snap["accepted_override_ids"] == []
    p = [c.post("/api/portfolio", json={"snapshot_id": s, "weights": {"severity": 1}}).json() for s in ("snap-raw", snap["id"])]
    cmp = c.post("/api/compare", json={"base_id": p[0]["id"], "alt_id": p[1]["id"]}).json()
    assert cmp["scope_changes"] == []


def test_end_to_end_real_data(real_data):
    c = make_client()
    snap, plans, cmp = flow(c, 900_000_000)
    check_tb(cmp)
    assert "BPS-124" in {s["building_id"] for s in plans["snap-raw"]["selected"]}
