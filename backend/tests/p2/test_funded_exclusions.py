"""Opt-in exclude_funded (FY27 capital-plan commitments) in portfolio_service."""

import sys
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import routes_plan
from app.contracts import OptionKind, PortfolioRequest
from app.optimizer import portfolio_service as ps
from app.optimizer.needs import DEFAULT_WEIGHTS
from p2_helpers import make_instance

MAJOR = {OptionKind.RENOVATE, OptionKind.ADD_RENOVATE, OptionKind.REPLACE}


def _row(rid, building_ids, candidates=None, method="coordinates", program=False):
    return {
        "id": rid, "fiscal_year": "FY27", "project_number": None, "project_title": f"project {rid}", "location": None,
        "publish_status": "In Design", "total_budget_usd": 1e6, "budget_is_program_total": program, "program_row_count": 1,
        "building_ids": building_ids, "candidate_building_ids": candidates if candidates is not None else building_ids,
        "match_method": method, "match_distance_m": 10.0, "source_id": "public_capital_plan_fy27", "page_or_key": rid,
        "label": "PUBLIC", "match_label": "DERIVED",
    }


ROWS = [
    _row("cp-a", ["T-000"]),
    _row("cp-b", ["T-002"], program=True),                       # program row: matched, budget never used
    _row("cp-c", [], candidates=["T-001", "T-003"], method="ambiguous"),  # ambiguous: ignored
    _row("cp-d", ["BPS-999"]),                                   # not a planning school: ignored
]


@pytest.fixture
def commitments(monkeypatch):
    calls = []
    fake = types.ModuleType("app.data")

    def list_commitments(building_id=None):
        calls.append(building_id)
        return [dict(r) for r in ROWS]

    fake.list_commitments = list_commitments
    monkeypatch.setitem(sys.modules, "app.data", fake)
    return calls


def _req(**kw):
    return PortfolioRequest(**{"snapshot_id": "snap-test", "budget_usd": 2e9, "weights": dict(DEFAULT_WEIGHTS), **kw})


def _run(opts, req, **kw):
    ids = sorted({o.building_id for o in opts})
    return ps.run_portfolio(req, options=opts, planning_building_ids=ids, system_groups={}, **kw)


def test_flag_off_is_identical_and_never_reads_commitments(rng, commitments):
    opts = make_instance(rng, 6)
    a = _run(opts, _req(), result_id="pf-same")
    b = _run(opts, _req(), result_id="pf-same", exclude_funded=False)
    assert a.result.model_dump_json() == b.result.model_dump_json()
    assert b.funded_exclusions is None and b.result.calculation_ids == []
    assert commitments == []


def test_flag_on_excludes_major_options_at_matched_schools_only(rng, commitments):
    opts = make_instance(rng, 6)  # T-000..T-005; a large budget would otherwise allow majors anywhere
    run = _run(opts, _req(), exclude_funded=True)
    res = run.result
    excluded = {(b, OptionKind(k)) for b, k in res.request.excluded}
    assert excluded == {(b, k) for b in ("T-000", "T-002") for k in MAJOR}
    assert not {(s.building_id, s.option) for s in res.selected} & excluded
    assert run.check.ok
    # repair stays available at matched schools
    assert {o.option for o in opts if o.building_id == "T-000"} - MAJOR == {OptionKind.REPAIR}
    # labeled: calculation record in the result, retrievable from P2-B's registry
    cid = ps.funded_calc_id(res.id)
    assert res.calculation_ids == [cid]
    from app.optimizer.calculations import get

    rec = get(cid)
    assert rec.value == 6 and set(rec.source_ids) == {"cp-a", "cp-b"} and rec.verified
    assert any("ambiguous commitment rows ignored" in a and "cp-c" in a for a in rec.assumptions)
    assert "ASSUMPTION" in rec.assumptions[0] and "never summed" in rec.assumptions[0]
    assert run.funded_exclusions["buildings"].keys() == {"T-000", "T-002"}


def test_flag_on_keeps_user_forced_and_excluded(rng, commitments):
    opts = make_instance(rng, 4)
    req = _req(forced=[("T-000", OptionKind.REPLACE)], excluded=[("T-003", OptionKind.REPAIR)])
    run = _run(opts, req, exclude_funded=True)
    res = run.result
    assert ("T-000", OptionKind.REPLACE) in {(s.building_id, s.option) for s in res.selected}
    ex = {(b, OptionKind(k)) for b, k in res.request.excluded}
    assert ("T-003", OptionKind.REPAIR) in ex and ("T-000", OptionKind.REPLACE) not in ex
    assert run.funded_exclusions["kept_forced"] == ["T-000 replace"]


def test_route_param_default_off_and_opt_in(rng, commitments, monkeypatch):
    opts = make_instance(rng, 5)
    monkeypatch.setattr(ps, "_load_options", lambda sid: opts)
    monkeypatch.setattr(ps, "_planning_ids", lambda o: sorted({x.building_id for x in o}))
    app = FastAPI()
    app.include_router(routes_plan.router)
    c = TestClient(app)
    body = {"snapshot_id": "snap-raw", "budget_usd": 2e9, "weights": DEFAULT_WEIGHTS}
    off = c.post("/api/portfolio", json=body).json()
    assert off["request"]["excluded"] == [] and off["calculation_ids"] == [] and commitments == []
    on = c.post("/api/portfolio?exclude_funded=true", json=body).json()
    assert len(on["request"]["excluded"]) == 6 and on["calculation_ids"] == [f"calc-funded-exclusions-{on['id']}"]


def test_flag_on_without_commitments_is_503(rng, monkeypatch):
    fake = types.ModuleType("app.data")  # no list_commitments
    monkeypatch.setitem(sys.modules, "app.data", fake)
    opts = make_instance(rng, 3)
    with pytest.raises(ps.ServiceUnavailable):
        _run(opts, _req(), exclude_funded=True)


def _real_data_available() -> bool:
    try:
        from app.data import db_path, list_commitments  # noqa: F401

        db_path()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _real_data_available(), reason="real data / commitments not available")
def test_real_data_flag_on_at_900m():
    from app.data import list_commitments, planning_building_ids
    from app.optimizer import sources
    from app.optimizer.options import build_options

    opts = build_options(sources.planning_profiles(), sources.cost_option_rows(), [])
    plan = list(planning_building_ids())
    req = PortfolioRequest(snapshot_id="snap-raw", budget_usd=900e6, weights=dict(DEFAULT_WEIGHTS))
    off = ps.run_portfolio(req, options=opts, planning_building_ids=plan)
    on = ps.run_portfolio(req, options=opts, planning_building_ids=plan, exclude_funded=True)
    assert off.check.ok and on.check.ok
    assert on.result.solver_status.value == "optimal"
    matched = {b for r in list_commitments() for b in r["building_ids"] if b in set(plan)}
    ex = {(b, OptionKind(k)) for b, k in on.result.request.excluded}
    assert {b for b, _ in ex} == matched and len(ex) == 3 * len(matched)
    assert not {(s.building_id, s.option) for s in on.result.selected} & ex
    assert off.result.request.excluded == [] and off.result.calculation_ids == []
