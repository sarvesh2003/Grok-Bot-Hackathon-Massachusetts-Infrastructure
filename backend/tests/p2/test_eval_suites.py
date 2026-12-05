import pytest

from app.optimizer import eval_suites as E

KEYS = {"name", "description", "passed", "total", "failures", "measured_at", "sample", "details", "seconds", "skipped", "note"}


def _real_data_available() -> bool:
    try:
        from app.data import db_path

        db_path()
        return True
    except Exception:
        return False


needs_data = pytest.mark.skipif(not _real_data_available(), reason="GROKATHON_DATA not set: real-data suites cannot run")


def _by_name(suites):
    return {s["name"]: s for s in suites}


def test_suite_shape_and_brute_force_without_real_data(monkeypatch):
    def no_data(self):
        raise E._Skip("real data unavailable (test)")

    monkeypatch.setattr(E._Data, "__init__", no_data)
    suites = E.solver_suites(quick=True) + E.case_suites(quick=True)
    for s in suites:
        assert set(s) == KEYS
        assert 0 <= s["passed"] <= s["total"]
        assert isinstance(s["failures"], list)
        assert isinstance(s["sample"], str) and isinstance(s["details"], dict)
    by = _by_name(suites)
    bf = by["solver.brute_force_agreement"]
    assert not bf["skipped"] and bf["total"] == 30 and bf["passed"] == 30
    assert bf["details"]["instances"] == 30 and "instances=30" in bf["sample"]
    # Missing data is reported as skipped with zero total, never as passed.
    for name, s in by.items():
        if name != "solver.brute_force_agreement":
            assert s["skipped"] and s["total"] == 0 and s["passed"] == 0 and "unavailable" in s["note"]


def test_suite_exception_is_reported_as_failure():
    def boom():
        raise ValueError("broken")

    s = E._suite("x", boom)
    assert s["total"] == 1 and s["passed"] == 0 and "ValueError: broken" in s["failures"][0] and not s["skipped"]


@needs_data
def test_real_data_suites_pass_and_report_samples():
    suites = _by_name(E.solver_suites(quick=True) + E.case_suites(quick=True))
    must_pass = [
        "solver.brute_force_agreement", "solver.checker_real_data", "solver.timing_real_data",
        "solver.infeasibility_reported", "solver.checker_tamper_detection",
        "case.quincy_public_answer", "case.techboston_scope_change", "case.bla_roof_escalation",
        "case.obryant_community_counterfactual",
    ]
    for name in must_pass:
        s = suites[name]
        assert not s["skipped"] and s["total"] > 0 and s["passed"] == s["total"], (name, s["failures"])

    tb = suites["case.techboston_scope_change"]["details"]["variants"]["accepted, rated 5 (documented override)"]
    (sc,) = tb["scope_changes"]
    assert sc["line_delta_usd"] == 3_904_000 and sc["mid_plan_cost_delta_usd"] == pytest.approx(4_392_000)
    assert suites["case.techboston_scope_change"]["details"]["variants"]["rejected"]["scope_changes"] == []

    q = suites["case.quincy_public_answer"]["details"]
    assert q["boiler_running_normally_tickets"] == 53 and q["context_lockout_tickets"]

    # Agent-shape sensitivity is a measured finding: it must run, whatever it finds.
    agent = suites["case.techboston_agent_shape"]
    assert not agent["skipped"] and agent["total"] > 0


@needs_data
def test_quick_run_is_under_twenty_seconds():
    import time

    t0 = time.perf_counter()
    E.solver_suites(quick=True)
    E.case_suites(quick=True)
    assert time.perf_counter() - t0 < 20


def test_output_validates_against_lane3_suite_model(monkeypatch):
    """P3-B's GET /api/eval validates each dict with app.agent.evals.Suite (sample: str)."""
    evals = pytest.importorskip("app.agent.evals")

    def no_data(self):
        raise E._Skip("real data unavailable (test)")

    monkeypatch.setattr(E._Data, "__init__", no_data)
    for s in E.solver_suites(quick=True) + E.case_suites(quick=True):
        d = dict(s)
        d["owner"] = "lane-2"
        evals.Suite.model_validate(d)
