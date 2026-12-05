"""AI evaluation suite (P3-B). Runs the same suites GET /api/eval serves, on real data."""

from pathlib import Path

import pytest

from app.agent.evals import run_all, suite_grounding_checker
from app.data import data_dir

HAS_DATA = (Path(data_dir()) / "schools.sqlite").exists()


def test_grounding_checker_catches_every_adversarial_case() -> None:
    s = suite_grounding_checker()
    assert s.passed == s.total == 8, s.failures


@pytest.mark.skipif(not HAS_DATA, reason="organizers' Grokathon data is not present")
def test_full_eval_on_real_data() -> None:
    report = run_all()
    by = {s.name: s for s in report.suites}
    assert not [s.name for s in report.suites if s.error], [(s.name, s.error) for s in report.suites if s.error]
    for firm in "ABC":
        assert by[f"pdf_extraction_rows_firm_{firm}"].passed == 180
    # firm A disagrees with the table only at the BLA roof (a real document conflict)
    a = by["pdf_condition_vs_table_firm_A"]
    assert (a.passed, a.total) == (179, 180)
    assert a.failures[0]["building_id"] == "BPS-049" and a.failures[0]["system"] == "Roof"
    assert by["pdf_vs_table_conflicts"].passed == by["pdf_vs_table_conflicts"].total
    assert by["draft_numbers_grounded"].passed == by["draft_numbers_grounded"].total > 0
    cross = by["draft_numbers_grounded_cross_building"]
    assert cross.total >= 100 and cross.passed == cross.total, cross.failures[:3]
    assert by["draft_abstains_without_building"].passed == by["draft_abstains_without_building"].total
    for s in report.suites:
        assert s.sample  # every suite states its sample size


@pytest.mark.skipif(not HAS_DATA, reason="organizers' Grokathon data is not present")
def test_eval_route_quick_and_cached() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.agent.routes_drafts import router

    app = FastAPI()
    app.include_router(router, prefix="/api")
    c = TestClient(app)
    first = c.get("/api/eval?quick=true")
    assert first.status_code == 200
    body = first.json()
    assert body["suites"] and all("passed" in s and "total" in s for s in body["suites"])
    assert c.get("/api/eval?quick=true").json()["measured_at"] == body["measured_at"]  # served from cache
